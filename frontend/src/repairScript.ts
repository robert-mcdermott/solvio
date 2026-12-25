// The independent R replay chooses the challenger before opening file C.
// This follows the training and validation tables from splineScript.
export const repairScript = `
fold_id <- function(n) {
  s <- 1701
  ord <- seq_len(n)
  for (i in n:2) {
    s <- (16807*s)%%2147483647
    j <- 1+s%%i
    ord[c(i,j)] <- ord[c(j,i)]
  }
  fold <- integer(n)
  fold[ord] <- (seq_len(n)-1)%%5
  fold
}
link <- function(p) if(binary) qlogis(pmin(1-1e-12,pmax(1e-12,p))) else p
calibrate <- function(method,p,outcome) {
  if(method %in% c("line","blend")) return(c(0,1))
  eta <- link(p)
  n <- length(eta)
  minor <- if(binary) min(sum(outcome),sum(1-outcome)) else n
  if (minor<5) return(NULL)
  if(method=="offset") {
    if(!binary) return(c(mean(outcome-eta),1))
    return(c(uniroot(function(k) mean(plogis(k+eta))-mean(outcome),c(-60,60),tol=1e-13)$root,1))
  }
  if(n<30 || minor<10) return(NULL)
  m <- if(binary) glm(outcome~eta,family=binomial(),control=glm.control(epsilon=1e-14,maxit=50)) else lm(outcome~eta)
  cf <- unname(coef(m))
  if(anyNA(cf) || cf[2]<=0 || (binary && (!m$converged || m$boundary || any(abs(cf[2]*eta)>40)))) return(NULL)
  cf
}
corrected <- function(pred,method,cf) {
  if(method=="line") return(pred[,1])
  if(method=="blend") return(rowMeans(pred))
  v <- cf[1]+cf[2]*link(pred[,2])
  if(binary) plogis(v) else v
}
pred_b <- frozen$predict(y)
fold <- fold_id(nrow(y))
original <- (y$v1-pred_b[,2])^2
offset_gap <- mean(pred_b[,2]-y$v1)^2-mean(pred_b[,1]-y$v1)^2
print(c(squared_bias_gap=offset_gap,centered_gap=mean(external[,3])-offset_gap))
better <- function(a,b) a<b*(1-1e-10)
candidate <- function(method) {
  cf <- calibrate(method,pred_b[,2],y$v1)
  if(is.null(cf)) return(NULL)
  errors <- numeric(nrow(y))
  wins <- 0
  for(k in 0:4) {
    keep <- fold!=k
    beta <- calibrate(method,pred_b[keep,2],y$v1[keep])
    if(is.null(beta)) return(NULL)
    h <- corrected(pred_b[!keep,,drop=FALSE],method,beta)
    errors[!keep] <- (h-y$v1[!keep])^2
    wins <- wins+better(sum(errors[!keep]),sum(original[!keep]))
  }
  data.frame(method,intercept=cf[1],slope=cf[2],error=mean(errors),wins,
    stable=wins>=4 && better(mean(errors),mean(original)))
}
choices <- do.call(rbind,lapply(c("line","blend","offset","scaled"),candidate))
print(choices)
eligible <- if(any(choices$stable)) subset(choices,stable) else choices
best <- Reduce(function(i,j) if(better(eligible$error[j],eligible$error[i])) j else i,
               seq_len(nrow(eligible)))
locked <- eligible[best,]
print(locked)
cuts <- quantile(x$v2,c(.25,.5,.75))
band <- function(v) factor(findInterval(v,cuts,left.open=TRUE),levels=0:3)
shared <- y$v2>=min(x$v2) & y$v2<=max(x$v2)
if(min(table(band(y$v2[shared])))>=5 && min(table(band(x$v2)))>0)
  print(c(unweighted=mean(external[shared,3]),
          weighted=sum(tapply(external[shared,3],band(y$v2[shared]),mean)*prop.table(table(band(x$v2))))))
`

export const testScript = `
stopifnot(all(original_names %in% names(d)),!anyDuplicated(names(d)))
third <- d[,original_names,drop=FALSE]
names(third) <- names(x)
for(j in seq_along(third)){
  input <- third[[j]]
  third[[j]] <- if(two[j]) match(input,levels_a[[j]])-1 else as.numeric(input)
  stopifnot(identical(is.na(input),is.na(third[[j]])))
}
third <- full(third)
stopifnot(nrow(third)>=30,!binary || min(sum(third$v1),sum(1-third$v1))>=10)
p <- frozen$predict(third)
updated <- corrected(p,locked$method,c(locked$intercept,locked$slope))
before <- (p[,2]-third$v1)^2
after <- (updated-third$v1)^2
constant <- (mean(x$v1)-third$v1)^2
interval <- function(delta) {
  width <- qt(.975,length(delta)-1)*sd(delta)/sqrt(length(delta))
  mean(delta)+c(0,-width,width)
}
test_change <- interval(after-before)
print(c(original=mean(before),corrected=mean(after)))
print(test_change)
if(mean(before)>0) print(100*test_change[1]/mean(before))
print(interval(after-constant))
supported <- Reduce('&',lapply(2:ncol(x),function(j)
  third[[j]]>=min(x[[j]]) & third[[j]]<=max(x[[j]])))
if(sum(supported)>=30 && (!binary || min(table(factor(third$v1[supported],levels=0:1)))>=10))
  print(interval((after-before)[supported]))
`

// Fixed training quantiles. No fit or choice uses cohort C.
export const probeScript = `
diagnose <- function(a,b=NULL) {
  if(length(a)<15 || (!is.null(b) && length(b)<15)) return(rep(NA_real_,3))
  v <- var(a)/length(a)
  estimate <- mean(a)
  df <- length(a)-1
  if(!is.null(b)){
    v <- v+var(b)/length(b)
    estimate <- estimate-mean(b)
    df <- min(df,length(b)-1)
  }
  if(v<=0) return(rep(NA_real_,3))
  estimate+c(0,-1,1)*qt(1-.05/6,df)*sqrt(v)
}
probe <- function(collect,pred) {
  r <- pred[,2]-collect$v1
  s <- pred[,1]-collect$v1
  delta <- r^2-s^2
  v <- collect$v2
  common <- v>=min(x$v2) & v<=max(x$v2) & cuts[1]!=cuts[3]
  outer <- v<=cuts[1] | v>cuts[3]
  rbind(calibration=diagnose(r),
    mix=diagnose(delta[common & outer],delta[common & !outer]),
    shape=diagnose((r-mean(r))^2-(s-mean(s))^2))
}
checks_b <- probe(y,pred_b)
print(checks_b[,1])
`
