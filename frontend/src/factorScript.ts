import type { FactorPlan } from './factorStudy.ts'

// Generate code from validated positions. No file names, headers or user prose
// are interpolated into the program.
const validationScript = `# Match by header, use training coding and never estimate on validation rows.

headers <- function(a) tolower(trimws(names(a)))
ids <- function(a) {
  j <- grep("^((subject|participant|patient|person|study|record|case|sample)?id|pid)$",gsub("[ _-]","",headers(a)))
  stopifnot(length(j)==1)
  tolower(trimws(a[[j]]))
}
cohort <- function(k,used,path=commandArgs(trailingOnly=TRUE)[k]){
v <- loadFile(path)
keys <- c(used,ids(v))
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
v
}
v <- cohort(2,ids(raw))
N <- nrow(v)
`

const externalScores = `pred <- function(m) if(binary) predict(m,v,type="response") else predict(m,v)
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
const correctionScores = `secondIDs <- ids(loadFile(commandArgs(trailingOnly=TRUE)[2]))
# Lock the proposed correction before opening the test file.
score <- function(z) if(binary) mean(z) else sqrt(mean(z))
predictOn <- function(m,data) if(binary) predict(m,data,type="response") else predict(m,data)
link <- function(p) if(binary) qlogis(pmax(1e-12,pmin(p,1-1e-12))) else p
adjust <- function(z,b) if(binary) plogis(b[1]+z*b[2]) else b[1]+z*b[2]
estimate <- function(z,y,scale){
  if(!scale) {
    a <- if(binary) uniroot(function(a) sum(plogis(z+a)-y),c(-60,60),tol=1e-12)$root else mean(y-z)
    return(c(a,1))
  }
  if(length(y)<30 || length(unique(z))<2 || (binary && min(table(factor(y,levels=0:1)))<10)) return(NULL)
  m <- if(binary) glm(y~z,family=binomial()) else lm(y~z)
  b <- unname(coef(m))
  if(any(!is.finite(b)) || b[2]<=0 || (binary && (!m$converged || any(abs(z*b[2])>40) ||
      abs(b[2])+1.95996398454*summary(m)$coefficients[2,2]>log(1e100)))) return(NULL)
  b
}
fold <- splitFold(nrow(v))
p <- predictOn(full,v)
z <- link(p)
loss <- (p-v$y)^2
better <- function(a,b) a<b*(1-1e-10)
candidate <- function(name,p,b=NULL,omit=NULL){
  e <- (p-v$y)^2
  wins <- sum(better(tapply(e,fold,sum),tapply(loss,fold,sum)))
  list(name=name,mse=mean(e),wins=wins,b=b,omit=omit)
}
calibrate <- function(scale){
  b <- estimate(z,v$y,scale)
  if(is.null(b)) return(NULL)
  held <- numeric(nrow(v))
  for(k in 0:4){
    i <- fold!=k
    part <- estimate(z[i],v$y[i],scale)
    if(is.null(part)) return(NULL)
    held[!i] <- adjust(z[!i],part)
  }
  candidate(if(scale) "Intercept and slope adjustment" else "Intercept adjustment",held,b)
}
omissions <- lapply(active,function(j) fit(setdiff(active,j)))
choices <- Filter(Negate(is.null),list(calibrate(FALSE),calibrate(TRUE)))
for(i in seq_along(active)) choices[[length(choices)+1]] <- candidate(
  paste("Omit",labels[active[i]]),predictOn(omissions[[i]],v),omit=i)
stable <- Filter(function(a) a$wins>=4 && better(a$mse,mean(loss)),choices)
winner <- Reduce(function(a,b) if(better(b$mse,a$mse)) b else a,
                 if(length(stable)) stable else choices)
test <- cohort(3,c(ids(raw),secondIDs))
original <- predictOn(full,test)
proposed <- if(is.null(winner$b)) predictOn(omissions[[winner$omit]],test) else adjust(link(original),winner$b)
originalLoss <- (test$y-original)^2
newLoss <- (test$y-proposed)^2
baseLoss <- (test$y-mean(d$y))^2
delta <- cbind(originalLoss-newLoss,baseLoss-newLoss)
seed <- 871
N <- nrow(test)
draws <- matrix(0,500,2)
for(b in 1:500){
  idx <- numeric(N)
  for(i in seq_len(N)){
    seed <- (seed*16807)%%2147483647
    idx[i] <- 1+seed%%N
  }
  draws[b,] <- colMeans(delta[idx,,drop=FALSE])
}
bounds <- apply(draws,2,function(x) sort(x)[c(13,488)])
verdict <- if(bounds[2,1]<0) "worse" else if(bounds[1,1]<=0) "uncertain" else if(!length(stable)) "exploratory" else if(bounds[1,2]<=0) "baseline" else "improved"
res <- data.frame(strategy=winner$name,qualified=length(stable)>0,verdict=verdict,
  calibrationBias=mean(p-v$y),originalBias=mean(original-test$y),proposedBias=mean(proposed-test$y),
  model=c("Original model","Proposed change","Training mean"),
  calibration=c(score(loss),score(winner$mse),score((v$y-mean(d$y))^2)),
  test=c(score(originalLoss),score(newLoss),score(baseLoss)),
  gain=mean(delta[,1]),lower=bounds[1,1],upper=bounds[2,1],
  reference=mean(delta[,2]),refLower=bounds[1,2],refUpper=bounds[2,2])
`
const pairedScript = `
# Optional third argument is the diagnostic copy with unconverted predictors.
if(length(commandArgs(trailingOnly=TRUE))==3) {
  prior <- cohort(3,ids(raw))
  stopifnot(identical(v$y,prior$y),identical(ids(loadFile(commandArgs(trailingOnly=TRUE)[2])),ids(loadFile(commandArgs(trailingOnly=TRUE)[3]))))
  uncorrected <- if(binary) predict(full,prior,type="response") else predict(full,prior)
  priorLoss <- (uncorrected-prior$y)^2
  delta <- priorLoss-loss
  seed <- 871
  samples <- numeric(500)
  for (b in seq_len(500)){
    idx <- integer(N)
    for(i in seq_len(N)){
      seed <- (seed*16807)%%2147483647
      idx[i] <- 1+seed%%N
    }
    samples[b] <- if(locked && !binary) sqrt(mean(priorLoss[idx]))-sqrt(mean(loss[idx])) else mean(delta[idx])
  }
  res$uncorrected <- if(binary) mean(priorLoss) else sqrt(mean(priorLoss))
  res$change <- if(locked) res$uncorrected-res$external else mean(delta)
  res$low <- sort(samples)[13]
  res$high <- sort(samples)[488]
  if(locked) {
    res$minimum <- minimum
    res$met <- res$low>=minimum & res$change>=minimum
    res$beatsMean <- mean(loss)<mean(ref) && wins[1]>=488
  }
}
`
export function factorScript(plan: FactorPlan, mappedDiagnostic = false, minimum?: number) {
  if (minimum !== undefined && (!mappedDiagnostic || !Number.isFinite(minimum) || minimum<=0))
    throw Error('Invalid threshold')
  const ids = [...new Set([...plan.predictors, ...(plan.previous ?? [])])]
  const columns = [plan.outcome, ...ids]
  if (columns.some((i) => !Number.isInteger(i) || i < 0 || i >= 100))
    throw Error('Invalid column position')
  const positions = (a: number[]) => a.map((i) => ids.indexOf(i) + 1).join(',')
  return `# Rscript --vanilla study.R original.csv${plan.external ? ' validation.csv' : ''}${plan.transport ? ' test.csv' : mappedDiagnostic ? ' diagnostic.csv' : ''} (or .tsv)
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
splitFold <- function(n){
order <- seq_len(n)
seed <- 1701
for(i in n:2) {
  seed <- (seed * 16807) %% 2147483647
  j <- 1 + seed %% i
  order[c(i,j)] <- order[c(j,i)]
}
fold <- integer(n)
fold[order] <- (seq_len(n)-1) %% 5
fold
}
fold <- splitFold(n)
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
${plan.external ? validationScript + (plan.transport ? correctionScores : externalScores) : ''}${mappedDiagnostic ? (minimum === undefined ? 'locked <- FALSE\n' : 'locked <- TRUE\nminimum <- '+minimum+'\nstopifnot(length(commandArgs(trailingOnly=TRUE))==3)\n') + pairedScript : ''}write.csv(res,stdout(),row.names=FALSE)
`
}
