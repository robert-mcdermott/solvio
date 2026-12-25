# Rows are observed outcome-exposure pairs. Preserve the original file order.
pool_exposure <- function(d, binary, seed) {
colnames(d)[1] <- "outcome"
missing <- colSums(is.na(d))
ord <- order(missing,seq_along(missing))
complete <- complete.cases(d)
stopifnot(sum(complete)>=max(20,5*ncol(d)),any(!complete))
if(binary) stopifnot(min(table(d[complete,1]))>=5*(ncol(d)-1))

# Draw standard normals in exactly the same order as the browser.
state <- seed
uniform <- function(n) {
  u <- numeric(n)
  for(i in seq_along(u)){
    state <<- (state*16807)%%2147483647
    u[i] <- state/2147483647
  }
  u
}
normal <- function(n) {
  u <- uniform(2*n)
  sqrt(-2*log(u[seq(1,2*n,2)]))*cos(2*pi*u[seq(2,2*n,2)])
}
fit <- function(x) {
  dat <- as.data.frame(x)
  m <- if(binary) glm(outcome~.,data=dat,family=binomial(),control=glm.control(epsilon=1e-14,maxit=50)) else lm(outcome~.,data=dat)
  stopifnot(!anyNA(coef(m)),!binary || m$converged)
  cbind(coef(m)[-1],diag(vcov(m))[-1])
}
display <- function(x) if(binary) exp(x) else x

M <- 20
fits <- replicate(M,{
  x <- d
  for(i in which(missing[ord]>0)) {
    j <- ord[i]
    ok <- !is.na(d[,j])
    prev <- ord[seq_len(i-1)]
    stopifnot(!anyNA(d[ok,prev]),length(unique(d[ok,j]))>2)
    X <- cbind(1,x[,prev,drop=FALSE])
    A <- X[ok,,drop=FALSE]
    model <- lm.fit(A,x[ok,j])
    stopifnot(model$rank==ncol(A))
    sigma <- sqrt(sum(model$residuals^2)/sum(normal(model$df.residual)^2))
    beta <- model$coefficients+sigma*qr.solve(A,normal(sum(ok)))
    donor <- drop(A%*%model$coefficients)
    tie <- uniform(sum(ok))
    target <- drop(X[!ok,,drop=FALSE]%*%beta)
    picks <- floor(uniform(length(target))*5)+1
    x[!ok,j] <- vapply(seq_along(target),function(k) {
      closest <- order(abs(donor-target[k]),donor,ifelse(donor<target[k],-tie,tie))[1:5]
      sorted <- closest[order(donor[closest],tie[closest])]
      x[ok,j][sorted[picks[k]]]
    },numeric(1))
  }
  fit(x)
},simplify=FALSE)
dfcom <- nrow(d)-ncol(d)
j <- 1
  q <- vapply(fits,function(f) f[j,1],numeric(1))
  U <- mean(vapply(fits,function(f) f[j,2],numeric(1)))
  B <- var(q)
  Tvar <- U+(1+1/M)*B
  lambda <- (1+1/M)*B/Tvar
  dfobserved <- (1-lambda)*dfcom*(dfcom+1)/(dfcom+3)
  df <- 1/(1/dfobserved+lambda^2/(M-1))
  bounds <- mean(q)+c(-1,1)*qt(.975,df)*sqrt(Tvar)
  c(6, nrow(d), display(mean(q)), display(bounds))
}

adjusted_check <- function(data, binary, terms, seed) {
  d <- as.matrix(data)
  full <- d[complete.cases(d),,drop=FALSE]
  stopifnot(all(is.finite(full)), !anyNA(d[,1:2]))
  centered <- scale(full, center=TRUE, scale=FALSE)
  rows <- lapply(terms, function(term) {
    if (term==6) return(pool_exposure(d,binary,seed))
    y <- full[,1]
    X <- full[,-1,drop=FALSE]
    if (term>0) X <- cbind(centered[,2]*centered[,term+1],X)
    if (binary) {
      m <- glm(y~X,family=binomial(),control=glm.control(epsilon=1e-14,maxit=50))
      stopifnot(m$converged,!m$boundary)
      width <- qnorm(.975)*sqrt(vcov(m)[2,2])
    } else {
      m <- lm(y~X)
      q <- m$qr
      weights <- backsolve(qr.R(q),t(qr.Q(q)))[match(2L,q$pivot),]
      width <- qt(.975,df.residual(m))*sqrt(sum((weights*residuals(m)/(1-hatvalues(m)))^2))
    }
    stopifnot(!anyNA(coef(m)))
    estimates <- unname(coef(m)[2])+c(0,-width,width)
    c(term,nrow(full),if(binary) exp(estimates) else estimates)
  })
  do.call(rbind,rows)
}
