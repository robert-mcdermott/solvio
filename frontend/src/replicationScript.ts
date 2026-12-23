// Keep the original study.R separately executable. This program reads the
// same three arguments, then checks B and C with the frozen training fit.
export const replicationScript = `# Rscript --vanilla investigate.R training.csv validation.csv diagnostic.csv
invisible(capture.output(source("study.R")))
options(digits=15)
b <- cohort(2,ids(raw),"earlier.csv")
old <- cohort(3,ids(raw),"earlier-diagnostic.csv")
stopifnot(identical(b$y,old$y),identical(row.names(b),row.names(old)))
predictFixed <- function(data) if(binary) predict(full,data,type="response") else predict(full,data)
score <- function(mse) if(binary) mse else sqrt(mse)
measure <- function(z,u,total) {
  aligned <- predictFixed(z)
  c(total=total,n=nrow(z),observed=mean(z$y),predicted=mean(aligned),uncorrectedPrediction=mean(predictFixed(u)),
    before=score(mean((predictFixed(u)-z$y)^2)),after=score(mean((aligned-z$y)^2)))
}
allB <- loadFile("earlier.csv")
allC <- loadFile(commandArgs(trailingOnly=TRUE)[2])
groups <- rbind(B=measure(b,old,nrow(allB)),C=measure(v,prior,nrow(allC)))
groups <- cbind(groups,without=NA_real_)
if (file.exists("site-groups.csv")) {
  sites <- read.csv("site-groups.csv")$group
  stopifnot(length(sites)==nrow(allC))
  keep <- sites[as.integer(row.names(v))]
  for (site in sort(unique(sites))) {
    take <- keep==site
    omitted <- measure(v[!take,],prior[!take,],sum(sites!=site))
    groups <- rbind(groups,c(measure(v[take,],prior[take,],sum(sites==site)),
                              without=unname(omitted["before"]-omitted["after"])))
    rownames(groups)[nrow(groups)] <- paste("Site",site)
  }
}
write.csv(groups,"cohort-checks.csv")
fields <- t(sapply(seq_len(ncol(v)),function(j){
  x <- b[[j]]
  y <- v[[j]]
  result <- c(earlierMean=mean(x),testMean=mean(y),
    earlierMissing=sum(allB[[j+1]]==""),testMissing=sum(allC[[j+1]]==""),
    split=NA_real_,standardized=NA_real_)
  cut <- if(all(x %in% c(0,1))) 0.5 else sort(x)[ceiling(length(x)/2)]
  a <- x<=cut
  k <- y<=cut
  if((j>1 || binary) && min(sum(a),sum(!a),sum(k),sum(!k))>=10) {
    weighted <- function(z) score(mean(a)*mean(z[k])+mean(!a)*mean(z[!k]))
    result["split"] <- cut
    result["standardized"] <- weighted(priorLoss)-weighted(loss)
  }
  result
}))
write.csv(fields,"field-checks.csv",row.names=FALSE)
excluded <- allC[[2]][!seq_len(nrow(allC)) %in% as.integer(row.names(v))]
excluded <- excluded[excluded!=""]
if(length(excluded)>=10) {
  vals <- if(binary) as.numeric(tolower(excluded) %in% c("yes","1","true","case")) else as.numeric(excluded)
  write.csv(data.frame(n=length(vals),observed=mean(vals)),"excluded-check.csv",row.names=FALSE)
}
`
