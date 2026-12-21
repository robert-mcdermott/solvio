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
  if (p.compare) return setup + trajectoryScript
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
x <- x[!is.na(x$y),]
span <- diff(range(x$time))
x$u <- 2*(x$time-min(x$time))/span-1
grouped <- nlevels(x$arm)==2
lo <- max(tapply(x$u,x$arm,min))
hi <- min(tapply(x$u,x$arm,max))
triples <- tapply(x$id,x$arm,function(id) sum(table(id)>=3))
distinct <- tapply(x$time,x$arm,function(t) length(unique(t)))
spec <- c("linear","quadratic","linearSlope","quadraticSlope")
models <- list()
summaryRows <- list()
for(id in spec) {
  q <- startsWith(id,"quadratic")
  s <- endsWith(id,"Slope")
  if ((q && (min(triples)<5 || min(distinct)<4)) || (s && min(triples)<8)) {
    message(id, " withheld for insufficient visit support")
    next
  }
  fixed <- if (q) {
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
if (!length(models)) stop("No supported models")
scores <- do.call(rbind,summaryRows)
eligible <- subset(scores,aic<=min(aic)+2)
winner <- eligible$model[order(eligible$parameters,eligible$aic)[1]]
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
