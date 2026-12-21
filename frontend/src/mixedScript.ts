import type { MixedPlan } from './mixed.ts'

// Only column positions and a bounded number enter the script, never labels.
export function mixedScript(p: MixedPlan) {
  const column = (i: number) => {
    if (!Number.isInteger(i) || i < 0 || i >= 100) throw Error('Invalid column')
    return 'd[[' + (i + 1) + ']]'
  }
  const grouped = p.group !== -1
  const setup = `# Rscript --vanilla study.R original.csv    (or .tsv)
# Requires nlme. Use the same unchanged input and confirm group order.
path <- commandArgs(trailingOnly=TRUE)[1]
d <- read.table(path,header=TRUE,sep=if(grepl("\\\\.tsv$",path,ignore.case=TRUE)) "\\t" else ",",
  colClasses="character",na.strings=NULL,check.names=FALSE,comment.char="",quote='"',fileEncoding="UTF-8-BOM")
d[] <- lapply(d,trimws)
value <- ${column(p.outcome)}
value[tolower(value) %in% c("","na","n/a","null")] <- NA
arm <- ${grouped ? column(p.group) : 'rep("Overall",nrow(d))'}
x <- data.frame(id=factor(${column(p.subject)}),time=as.numeric(${column(p.time)}),y=as.numeric(value),
  arm=factor(arm,levels=sort(unique(arm),method="radix")))
stopifnot(!anyDuplicated(x[c("id","time")]),!anyNA(x$time),all(is.na(value)==is.na(x$y)))
`
  if (p.compare)
    return (
      setup +
      'extended <- ' +
      (p.investigate ? 'TRUE' : 'FALSE') +
      '\nshared <- ' +
      (p.sharedSchedule ? 'TRUE' : 'FALSE') +
      '\n' +
      trajectoryScript +
      (p.investigate ? checksScript : '')
    )
  return (
    setup +
    `visits <- sort(unique(x$time))
x$u <- (x$time-min(visits))/diff(range(visits))
x <- x[!is.na(x$y),]
fit <- nlme::lme(y ~ ${grouped ? 'u * arm' : 'u'},random= ~ 1 | id,data=x,method="REML")
print(summary(fit))
print(nlme::VarCorr(fit))
L <- model.matrix(~ ${grouped ? 'u * arm' : 'u'},data=expand.grid(u=c(0,1),arm=levels(x$arm)))
C <- L[seq(2,nrow(L),2),,drop=FALSE]-L[seq(1,nrow(L),2),,drop=FALSE]
if(nrow(C)==2) C <- rbind(C,C[2,]-C[1,])
est <- as.vector(C %*% nlme::fixef(fit))
half <- qnorm(.975)*sqrt(diag(C %*% vcov(fit) %*% t(C)))
print(data.frame(group=c(levels(x$arm),if(nlevels(x$arm)==2)"Second minus first"),
  change=est,lower=est-half,upper=est+half),digits=10)
coverage <- table(x$arm,factor(x$time,levels=visits))
print(coverage)
delta <- ${p.delta === null ? 'fit$sigma' : String(Number(p.delta))}
weight <- sum(1-coverage[,length(visits)]/coverage[,1])
target <- tail(est,1)
cat("Contrast",target,"SE",tail(half,1)/qnorm(.975),"Residual variance",fit$sigma^2,"\\n")
if(weight>0) cat("Scenario range",target+c(-1,1)*delta*weight,"Tipping shift",abs(target)/weight,"\\n")
`
  )
}

const trajectoryScript = String.raw`
allRows <- x
x <- x[!is.na(x$y),]
repeated <- function(x) min(tapply(x$id,x$arm,function(ids) sum(table(ids)>=2)))
compareFits <- function(x) {
span <- diff(range(x$time))
x$u <- 2*(x$time-min(x$time))/span-1
grouped <- nlevels(x$arm)==2
lo <- max(tapply(x$u,x$arm,min))
hi <- min(tapply(x$u,x$arm,max))
triples <- tapply(x$id,x$arm,function(id) sum(table(id)>=3))
distinct <- tapply(x$time,x$arm,function(t) length(unique(t)))
spec <- c("linear","quadratic","linearSlope","quadraticSlope")
if(extended) spec <- c(spec,"spline","splineSlope")
if(repeated(x)<8 || min(distinct)<3) return(NULL)
models <- list()
summaryRows <- list()
for(id in spec) {
  q <- startsWith(id,"quadratic")
  s <- endsWith(id,"Slope")
  if ((q && (min(triples)<5 || min(distinct)<4)) || (s && min(triples)<8)) {
    message(id, " withheld for insufficient visit support")
    next
  }
  fixed <- if(startsWith(id,"spline")) {
    if(min(triples)<8 || min(distinct)<5) next
    if(grouped) y~splines::ns(u,knots=c(-1/3,1/3),Boundary.knots=c(-1,1))*arm else
      y~splines::ns(u,knots=c(-1/3,1/3),Boundary.knots=c(-1,1))
  } else if (q) {
    if (grouped) y~(u+I(u^2))*arm else y~u+I(u^2)
  } else if (grouped) y~u*arm else y~u
  fit <- try(nlme::lme(fixed,random=if(s) ~u|id else ~1|id,data=x,method="ML",
           control=nlme::lmeControl(msMaxIter=300,msMaxEval=600)), silent=TRUE)
  if (inherits(fit,"try-error")) {message(id," did not converge"); next}
  D <- as.matrix(nlme::getVarCov(fit,type="random.effects"))
  if (any(abs(log(sqrt(diag(D))/fit$sigma))>7.95) ||
      (s && abs(cov2cor(D)[1,2])>tanh(3.8))) {
    message(id," boundary fit withheld")
    next
  }
  grid <- expand.grid(u=c(lo,hi),arm=levels(x$arm))
  L <- model.matrix(delete.response(terms(fixed)),grid)
  C <- L[2,]-L[1,]
  if(grouped) C <- L[4,]-L[3,]-C
  change <- sum(C*nlme::fixef(fit))
  se <- sqrt(drop(C %*% vcov(fit) %*% C))
  models[[id]] <- fit
  summaryRows[[id]] <- data.frame(model=id, parameters=attr(logLik(fit),"df"),
    aic=AIC(fit),change=change,se=se,noise=fit$sigma^2,
    slopeSD=if(s) sqrt(D[2,2])*2/span else 0)
}
if (!length(models)) return(NULL)
scores <- do.call(rbind,summaryRows)
eligible <- subset(scores,aic<=min(aic)+2)
winner <- eligible$model[order(eligible$parameters,eligible$aic)[1]]
list(models=models,winner=winner,scores=scores,span=span,origin=min(x$time),lo=lo,hi=hi)
}
main <- compareFits(x)
if(is.null(main)) stop("No supported models")
models <- main$models
scores <- main$scores
winner <- main$winner
span <- main$span
print(scores,digits=10)
for(i in seq_len(nrow(scores))) {
  values <- unlist(scores[i,c("aic","change","se","noise","slopeSD")])
  cat("Candidate",scores$model[i],sprintf("%.12g",values),"\n")
}
cat("Selected",winner,"\n")
print(summary(models[[winner]]))
# Keep participant-level output local. Slope deviations use the original time unit.
if(endsWith(winner,"Slope")) {
  deviations <- nlme::ranef(models[[winner]])$u*2/span
  cat("Range of participant slope deviations",range(deviations),"\n")
}
`
const checksScript = String.raw`
# Refit from scratch, holding out all visits for the same IDs together.
if(repeated(x)>=10) {
  folds <- integer(nrow(x))
  for(a in levels(x$arm)) {
    idx <- which(x$arm==a)
    ids <- as.character(x$id[idx])
    folds[idx] <- (match(ids,sort(unique(ids),method="radix"))-1) %% 5
  }
  losses <- list()
  for(k in 0:4) {
    training <- compareFits(x[folds!=k,])
    if(is.null(training)) next
    test <- x[folds==k,]
    test$u <- 2*(test$time-training$origin)/training$span-1
    for(id in names(training$models)) {
      fit <- training$models[[id]]
      X <- model.matrix(delete.response(terms(formula(fit))),test)
      error <- test$y-drop(X%*%nlme::fixef(fit))
      loss <- sum(tapply(error^2,test$id,mean),na.rm=TRUE)
      losses[[id]] <- c(losses[[id]],loss)
      if(id==training$winner) losses$automatic <- c(losses$automatic,loss)
    }
  }
  for(id in names(losses)) if(length(losses[[id]])==5)
    cat("Validation",id,sprintf("%.10g",sqrt(sum(losses[[id]])/length(unique(x$id)))),"\n")
}
# Reconstruct shift effects by GLS with the fitted covariance held fixed.
if(shared) {
  plan <- merge(unique(x[c("id","arm")]),unique(allRows["time"]),by=NULL)
  allRows <- merge(plan,allRows,all.x=TRUE)
}
fit <- models[[winner]]
fixed <- delete.response(terms(formula(fit)))
G <- as.matrix(nlme::getVarCov(fit,type="random.effects"))/fit$sigma^2
for(a in levels(x$arm)) {
  observed <- x[x$arm==a,]
  d <- subset(allRows,arm==a & time>=min(observed$time) & time<=max(observed$time))
  d$u <- 2*(d$time-main$origin)/main$span-1
  last <- tapply(observed$time,observed$id,max)[as.character(d$id)]
  flags <- cbind(gap=is.na(d$y)&d$time<last,terminal=is.na(d$y)&d$time>last)*1
  design <- function(u) {
    grid <- data.frame(u=u,arm=factor(a,levels=levels(x$arm)))
    model.matrix(fixed,grid)[,seq_len(length(nlme::fixef(fit))/nlevels(x$arm)),drop=FALSE]
  }
  X <- design(d$u)
  W <- X
  for(idx in split(seq_len(nrow(d)),droplevels(d$id))) {
    Z <- cbind(1,d$u[idx])[,seq_len(nrow(G)),drop=FALSE]
    W[idx,] <- X[idx,,drop=FALSE]-Z%*%solve(solve(G)+crossprod(Z),crossprod(Z,X[idx,,drop=FALSE]))
  }
  delta <- design(main$hi)-design(main$lo)
  weight <- delta %*% solve(crossprod(W,X),crossprod(W,flags))
  cat("ShiftWeights",sprintf("%.10g",weight),"\n")
}
`
