// Independent basis and solvers. No observations, model estimates or user
// strings are interpolated into the exported program.
export const splineScript = `
# Complete rows x and y. All fitting and preprocessing use training rows only.
train_spline <- function(d) {
  bounds <- as.numeric(quantile(d$v2,c(.05,.95)))
  stopifnot(diff(bounds)>0, length(unique(d$v2))>=8, nrow(d)>=max(24,5*(ncol(d)+2)))
  if(binary) stopifnot(min(sum(d$v1),sum(1-d$v1))>=5*(ncol(d)+1))
  interior <- bounds[1]+diff(bounds)*c(1,2)/3
  design <- function(v) {
    cbind(1,splines::ns(v$v2, knots=interior, Boundary.knots=bounds),
          as.matrix(v[,-(1:2),drop=FALSE]))
  }
  fit_model <- function(X) {
    m <- if(binary) glm.fit(X,d$v1,family=binomial(),control=glm.control(epsilon=1e-14,maxit=50)) else lm.fit(X,d$v1)
    stopifnot(!anyNA(m$coefficients),!binary || (m$converged && !m$boundary))
    m
  }
  line <- function(v) cbind(1,as.matrix(v[,-1,drop=FALSE]))
  a <- fit_model(line(d))
  b <- fit_model(design(d))
  response <- if(binary) plogis else identity
  predict_both <- function(v) cbind(additive=response(drop(line(v)%*%a$coefficients)),
    spline=response(drop(design(v)%*%b$coefficients)))
  list(bounds=bounds,design=design,fit=b,predict=predict_both)
}
compare_loss <- function(m,v) {
  e <- (m$predict(v)-v$v1)^2
  cbind(e,change=e[,2]-e[,1])
}
frozen <- train_spline(x)
external <- compare_loss(frozen,y)
in_range <- Reduce('&',lapply(2:ncol(x),function(j)
  y[[j]]>=min(x[[j]]) & y[[j]]<=max(x[[j]])))
score <- function(use) {
  d <- external[use,,drop=FALSE]
  if(nrow(d)<30 || (binary && min(sum(y$v1[use]),sum(1-y$v1[use]))<10)) return(NULL)
  width <- qt(.975,nrow(d)-1)*sd(d[,3])/sqrt(nrow(d))
  c(colMeans(d),lower=mean(d[,3])-width,upper=mean(d[,3])+width)
}
validation <- score(rep(TRUE,nrow(y)))
print(validation)
if(any(!in_range)) print(score(in_range))

cross_validation <- function(d) {
  state <- 7523
  order <- seq_len(nrow(d))-1
  for(j in nrow(d):2) {
    state <- (state*16807)%%2147483647
    k <- 1+floor(j*state/2147483647)
    order[c(j,k)] <- order[c(k,j)]
  }
  fold <- order%%5
  mean(unlist(lapply(0:4,function(i) {
    m <- train_spline(d[fold!=i,])
    compare_loss(m,d[fold==i,])[,3]
  })))
}
cv_change <- tryCatch(cross_validation(x),error=function(e) NA_real_)
print(cv_change)

# Pointwise intervals for fitted means at a fixed empirical covariate mix.
X <- frozen$design(x)
m <- frozen$fit
if(binary) {
  V <- solve(crossprod(X,X*as.numeric(m$fitted.values*(1-m$fitted.values))))
  critical <- qnorm(.975)
} else {
  Q <- qr.Q(m$qr)
  w <- backsolve(qr.R(m$qr),t(Q))[order(m$qr$pivot),,drop=FALSE]
  V <- crossprod(t(w)*(m$residuals/(1-rowSums(Q^2))))
  critical <- qt(.975,m$df.residual)
}
grid <- seq(frozen$bounds[1],frozen$bounds[2],length.out=41)
predictions <- t(vapply(grid,function(t) {
  v <- x
  v$v2 <- t
  fitted <- frozen$predict(v)
  p <- fitted[,2]
  g <- colMeans(frozen$design(v)*if(binary) p*(1-p) else 1)
  limits <- mean(p)+c(-1,1)*critical*sqrt(drop(g%*%V%*%g))
  if(binary) limits <- pmax(0,pmin(1,limits))
  c(exposure=t,colMeans(fitted),lower=limits[1],upper=limits[2])
},numeric(5)))
print(predictions)
`
