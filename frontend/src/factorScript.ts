import type { FactorPlan } from './factorStudy.ts'

// Generate code from validated positions. No file names, headers or user prose
// are interpolated into the program.
export function factorScript(plan: FactorPlan) {
  const ids = [...new Set([...plan.predictors, ...(plan.previous ?? [])])]
  const columns = [plan.outcome, ...ids]
  if (columns.some((i) => !Number.isInteger(i) || i < 0 || i >= 100))
    throw Error('Invalid column position')
  const positions = (a: number[]) => a.map((i) => ids.indexOf(i) + 1).join(',')
  return `# Rscript --vanilla study.R original.csv (or .tsv)
path <- commandArgs(trailingOnly=TRUE)[1]
d <- read.table(path,header=TRUE,sep=if(grepl("\\\\.tsv$",path,ignore.case=TRUE)) "\\t" else ",",
  colClasses="character",na.strings=NULL,check.names=FALSE,comment.char="",quote='"',fileEncoding="UTF-8-BOM")
d <- d[c(${columns.map((i) => i + 1).join(',')})]
labels <- names(d)[-1]
names(d) <- c("y",paste0("x",seq_along(labels)))
d[] <- lapply(d,function(v) {
  v <- tolower(trimws(v))
  v[v %in% c("", "na", "n/a", "null")] <- NA
  if(length(unique(na.omit(v)))==2) return(ifelse(is.na(v),NA_real_,as.numeric(v %in% c("1","yes","case","true"))))
  as.numeric(v)
})
binary <- length(unique(na.omit(d$y)))==2
d <- d[complete.cases(d),]
n <- nrow(d)
active <- c(${positions(plan.predictors)})
previous <- c(${positions(plan.previous ?? [])})
fit <- function(keys,data=d) {
  form <- if(length(keys)) reformulate(paste0("x",keys),response="y") else y~1
  if(binary) glm(form,data=data,family=binomial()) else lm(form,data=data)
}
scaleEffect <- function(b) if(binary) exp(b) else b
full <- fit(active)
co <- summary(full)$coefficients[-1,,drop=FALSE]
critical <- if(binary) qnorm(.975) else qt(.975,df.residual(full))
drop <- which.max(cooks.distance(full))
deletedFit <- fit(active,d[-drop,])
deleted <- scaleEffect(coef(deletedFit)[-1])
deletedSE <- summary(deletedFit)$coefficients[-1,2]
deletedCritical <- if(binary) qnorm(.975) else qt(.975,df.residual(deletedFit))
stable <- sign(coef(deletedFit)[-1])==sign(co[,1]) & abs(coef(deletedFit)[-1])>deletedCritical*deletedSE
# Reproduce the deterministic five folds using double arithmetic.
order <- seq_len(n)
seed <- 1701
for(i in n:2) {
  seed <- (seed * 16807) %% 2147483647
  j <- 1 + seed %% i
  order[c(i,j)] <- order[c(j,i)]
}
fold <- integer(n)
fold[order] <- (seq_len(n)-1) %% 5
loss <- function(keys) {
  lapply(0:4,function(k) {
    m <- fit(keys,d[fold!=k,])
    test <- d[fold==k,]
    z <- if(binary) predict(m,test,type="response") else predict(m,test)
    (test$y-z)^2
  })
}
sums <- function(v) vapply(v,sum,numeric(1))
null <- sums(loss(integer()))
predError <- loss(active)
joint <- sums(predError)
reduced <- lapply(active,function(j) loss(setdiff(active,j)))
without <- sapply(reduced,sums)
delta <- sapply(reduced,unlist)-unlist(predError)
# Draw paired rows in fold order, with predictions held fixed.
if(length(previous)) {
  prior <- unlist(loss(previous))
  change <- prior-unlist(predError)
  delta <- cbind(delta, if(sum(change)>0) change else -change)
}
positive <- numeric(ncol(delta))
seed <- 871
for(b in 1:500) {
  idx <- numeric(n)
  for(i in seq_len(n)) {
    seed <- (seed * 16807) %% 2147483647
    idx[i] <- 1 + seed %% n
  }
  positive <- positive + (colSums(delta[idx,,drop=FALSE])>0)
}
metric <- function(s) if(binary) sum(s)/n else sqrt(sum(s)/n)
res <- data.frame(factor=labels[active],
  crude=sapply(active,function(j) scaleEffect(unname(coef(fit(j))[2]))),
  adjusted=scaleEffect(co[,1]),lower=scaleEffect(co[,1]-critical*co[,2]),
  upper=scaleEffect(co[,1]+critical*co[,2]),holm=p.adjust(co[,4],"holm"),
  omit=deleted,gain=100*(colSums(without)-sum(joint))/sum(null),
  folds=colSums(without>joint),positive=positive[seq_along(active)],baseline=metric(null),joint=metric(joint))
res$held <- with(res, joint < baseline & gain > 0 & folds >= 4 & positive >= 488 & holm < .05 & stable)
nullValue <- if(binary) 1 else 0
res$restored <- sapply(seq_along(active),function(i) {
  if((res$crude[i]-nullValue)*(res$adjusted[i]-nullValue)>=0) return("")
  alternatives <- active[-i]
  restored <- sapply(alternatives,function(j) {
    estimate <- scaleEffect(coef(fit(setdiff(active,j)))[paste0("x",active[i])])
    (estimate-nullValue)*(res$crude[i]-nullValue)>0
  })
  paste(labels[alternatives[restored]], collapse=", ")
})
if(length(previous)) {
  res$previous <- metric(prior)
  res$repeated <- tail(positive,1)
}
write.csv(res,stdout(),row.names=FALSE)
`
}
