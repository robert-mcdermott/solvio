import type { MixedPlan } from './mixed.ts'

// Only column positions and a bounded number enter the script, never labels.
export function mixedScript(p: MixedPlan) {
  const column = (i: number) => {
    if (!Number.isInteger(i) || i < 0 || i >= 100) throw Error('Invalid column')
    return 'd[[' + (i + 1) + ']]'
  }
  const grouped = p.group !== -1
  return `# Rscript --vanilla study.R original.csv    (or .tsv)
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
visits <- sort(unique(x$time))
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
}
