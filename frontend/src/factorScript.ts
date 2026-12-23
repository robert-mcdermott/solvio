import type { FactorPlan } from './factorStudy.ts'

// Generate code from validated positions. No file names, headers or user prose
// are interpolated into the program.
const validationScript = `# Match by header, use training coding and never estimate on validation rows.
v <- loadFile(commandArgs(trailingOnly=TRUE)[2])
headers <- function(a) tolower(trimws(names(a)))
ids <- function(a) {
  j <- grep("^((subject|participant|patient|person|study|record|case|sample)?id|pid)$",gsub("[ _-]","",headers(a)))
  stopifnot(length(j)==1)
  tolower(trimws(a[[j]]))
}
keys <- c(ids(raw),ids(v))
stopifnot(!anyDuplicated(keys),!any(keys %in% c("","na","n/a","null")))
needed <- c(1,1+active)
requested <- headers(raw)[columns[needed]]
pos <- match(requested,headers(v))
stopifnot(!anyNA(pos),!anyDuplicated(headers(v)[headers(v) %in% requested]))
v <- v[pos]
names(v) <- names(d)[needed]
for(i in seq_along(v)){
  a <- tolower(trimws(raw[[columns[needed[i]]]]))
  levels <- unique(a[!a %in% c("", "na", "n/a", "null")])
  b <- tolower(trimws(v[[i]]))
  b[b %in% c("", "na", "n/a", "null")] <- NA
  if(length(levels)==2){
    stopifnot(all(is.na(b)|b %in% levels))
    v[[i]] <- ifelse(is.na(b),NA_real_,as.numeric(b %in% c("1","yes","case","true")))
  }else{
    v[[i]] <- as.numeric(b)
    stopifnot(all(is.na(b)|is.finite(v[[i]])))
  }
}
v <- v[complete.cases(v),]
N <- nrow(v)
stopifnot(N>=30, length(unique(v$y))>1, !binary || min(table(v$y))>=10)
pred <- function(m) if(binary) predict(m,v,type="response") else predict(m,v)
p <- pred(full)
loss <- (p-v$y)^2
ref <- (mean(d$y)-v$y)^2
diffs <- sapply(active,function(j) (pred(fit(setdiff(active,j)))-v$y)^2-loss)
wins <- numeric(1+length(active))
seed <- 871
paired <- cbind(ref-loss,diffs)
for(b in 1:500){
  idx <- numeric(N)
  for(i in seq_len(N)){
    seed <- (seed*16807)%%2147483647
    idx[i] <- 1+seed%%N
  }
  wins <- wins+(colSums(paired[idx,,drop=FALSE])>0)
}
res$external <- if(binary) mean(loss) else sqrt(mean(loss))
res$externalGain <- 100*colMeans(diffs)/mean(ref)
res$externalWins <- wins[-1]
res$baseWins <- wins[1]
res$confirmed <- res$held & mean(loss)<mean(ref) & wins[1]>=488 & res$externalGain>0 & res$externalWins>=488
res$bias <- mean(p-v$y)
res$shift <- sapply(active+1,function(i) (mean(v[[i]])-mean(d[[i]]))/sqrt(mean((d[[i]]-mean(d[[i]]))^2)))
res$outside <- sapply(active+1,function(i) sum(v[[i]]<min(d[[i]]) | v[[i]]>max(d[[i]])))
res$lowerGain <- res$upperGain <- NA_real_
for(i in seq_along(active)){
  x <- d[[active[i]+1]]
  boundary <- if(setequal(x,c(0,1))) .5 else sort(x)[ceiling(n/2)]
  below <- v[[active[i]+1]]<=boundary
  res$split[i] <- boundary
  if(sum(below)>=10 && sum(!below)>=10){
    res$lowerGain[i] <- 100*mean(diffs[below,i])/mean(ref)
    res$upperGain[i] <- 100*mean(diffs[!below,i])/mean(ref)
  }
}
`
export function factorScript(plan: FactorPlan) {
  const ids = [...new Set([...plan.predictors, ...(plan.previous ?? [])])]
  const columns = [plan.outcome, ...ids]
  if (columns.some((i) => !Number.isInteger(i) || i < 0 || i >= 100))
    throw Error('Invalid column position')
  const positions = (a: number[]) => a.map((i) => ids.indexOf(i) + 1).join(',')
  return `# Rscript --vanilla study.R original.csv${plan.external ? ' validation.csv' : ''} (or .tsv)
path <- commandArgs(trailingOnly=TRUE)[1]
loadFile <- function(path) read.table(path,header=TRUE,sep=if(grepl("\\\\.tsv$",path,ignore.case=TRUE)) "\\t" else ",",
  colClasses="character",na.strings=NULL,check.names=FALSE,comment.char="",quote='"',fileEncoding="UTF-8-BOM")
raw <- loadFile(path)
columns <- c(${columns.map((i) => i + 1).join(',')})
d <- raw[columns]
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
${plan.external ? validationScript : ''}write.csv(res,stdout(),row.names=FALSE)
`
}
