import type { SurvivalValidationPlan } from './survivalValidation.ts'

// Export numeric positions only. Headers, IDs and values stay in the source files.
export function survivalValidationScript(p: SurvivalValidationPlan) {
  const columns = [p.id, p.time, p.event, ...p.predictors]
  if (
    !Number.isFinite(p.horizon) ||
    p.horizon <= 0 ||
    columns.some((i) => !Number.isInteger(i) || i < 0 || i >= 100)
  )
    throw Error('Invalid validation settings.')
  return `# Rscript --vanilla study.R training.csv validation.csv  (or .tsv)
library(survival)
paths <- commandArgs(trailingOnly=TRUE)
stopifnot(length(paths)==2)
h <- ${p.horizon}
read <- function(path) {
  x <- read.table(path,header=TRUE,sep=if(grepl("\\\\.tsv$",path,ignore.case=TRUE)) "\\t" else ",",
    colClasses="character", na.strings=NULL, check.names=FALSE, comment.char="", quote='"',fileEncoding="UTF-8-BOM")
  names(x) <- tolower(trimws(names(x)))
  x[] <- lapply(x, function(v) {
    v <- trimws(v)
    v[tolower(v) %in% c("", "na", "n/a", "null")] <- NA
    v
  })
  x
}
a <- read(paths[1])
b <- read(paths[2])
fields <- names(a)[c(${columns.map((i) => i + 1).join(',')})]
stopifnot(all(fields %in% names(b)), !anyDuplicated(fields))
ids <- sub("^0+(?=[0-9]+$)", "", tolower(c(a[[fields[1]]], b[[fields[1]]])), perl=TRUE)
stopifnot(!anyNA(ids), !anyDuplicated(ids))
prepare <- function(x) {
  d <- x[fields[-1]]
  names(d) <- c("time","event",paste0("x",seq_len(ncol(d)-2)))
  d[] <- lapply(d, function(v) {
    z <- as.numeric(v)
    stopifnot(all(is.na(v) | is.finite(z)))
    z
  })
  stopifnot(all(d$time>0), all(d$event %in% 0:1))
  na.omit(d)
}
a <- prepare(a)
b <- prepare(b)
vars <- names(a)[-(1:2)]
terms <- list(original=vars)
if(length(vars)>1) terms$first <- vars[1]
skew <- sapply(a[vars],function(x) if(min(x)<0 || length(unique(x))<=2) -Inf else mean(((x-mean(x))/sd(x))^3))
if(max(skew)>1) {
  j <- which.max(skew)
  if(min(b[[vars[j]]])>=0) {
    terms$transformed <- vars
    terms$transformed[j] <- paste0("log1p(",vars[j],")")
  }
}
fits <- lapply(terms,function(xs) coxph(reformulate(xs,response="Surv(time,event)"),a,ties="breslow",x=TRUE))
obs <- summary(survfit(Surv(time,event)~1,b),times=h)
scores <- b[c("time","event")]
for (k in names(fits)) scores[[k]] <- predict(fits[[k]],newdata=b,type="lp")
cc <- concordance(reformulate(names(fits),response="Surv(time,event)"),data=scores,reverse=TRUE)
V <- as.matrix(cc$var)
inside <- Reduce(function(x,y) x & y,lapply(vars,function(v) b[[v]]>=min(a[[v]]) & b[[v]]<=max(a[[v]])))
withinC <- NA_real_
if(!all(inside) && sum(inside)>=30 && sum(b$event[inside])>=10)
  withinC <- concordance(Surv(time,event)~original,scores[inside,],reverse=TRUE)$concordance
trend <- function(model) tryCatch(tail(cox.zph(model,transform="identity")$table[,"p"],1),
                                   error=function(e) NA_real_)
results <- do.call(rbind,lapply(seq_along(fits),function(i) {
  fit <- fits[[i]]
  lp <- scores[[i+2]]
  cal <- coxph(Surv(time,event)~lp,b,ties="breslow",x=TRUE)
  bh <- basehaz(fit,centered=TRUE)
  H <- max(bh$hazard[bh$time<=h])
  # Match the centering used by basehaz, including binary predictors.
  eta <- predict(fit,newdata=b,type="lp",reference="sample")
  data.frame(model=names(fits)[i],training=concordance(fit)$concordance,
    validation=cc$concordance[i],se=sqrt(V[i,i]),
    changeSE=sqrt(max(0,V[i,i]+V[1,1]-2*V[i,1])),
    slope=unname(coef(cal)),slopeSE=sqrt(vcov(cal)[1,1]),
    predicted=mean(-expm1(-H*exp(eta))),observed=1-obs$surv,
    trainingPH=trend(fit),
    validationPH=trend(cal),withinOriginal=withinC)
}))
write.csv(results,stdout(),row.names=FALSE)
`
}
