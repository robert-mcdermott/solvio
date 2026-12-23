// Numeric positions and reference values are data in tests.csv, never code.
export const explanationScript = `# Rscript --vanilla check.R training.csv validation.csv diagnostic.csv
invisible(capture.output(source("study.R")))
options(digits=15)
tests <- read.csv("tests.csv")
earlier <- cohort(2,ids(raw),"earlier.csv")
allD <- loadFile(commandArgs(trailingOnly=TRUE)[2])
scored <- as.integer(row.names(v))
score <- function(x) if(binary) x else sqrt(x)
run <- function(test) {
  kind <- test$kind
  n <- nrow(v)
  unavailable <- function(reason) data.frame(kind,estimate=NA,low=NA,high=NA,decision=reason)
  gain <- function(i) score(mean(priorLoss[i]))-score(mean(loss[i]))
  if(kind=="mix"){
    j <- test$index+1
    weight <- mean(earlier[[j]]<=test$split)
    left <- v[[j]]<=test$split
    if(min(sum(left),sum(!left))<10) return(unavailable("groups"))
    estimate <- function(i){
      a <- i[left[i]]
      b <- i[!left[i]]
      weighted <- function(z) score(weight*mean(z[a])+(1-weight)*mean(z[b]))
      weighted(priorLoss)-weighted(loss)-gain(i)
    }
  } else if(kind=="site"){
    if(test$sitesMatched==0) return(unavailable("sites"))
    if(!file.exists("site-groups.csv")) return(unavailable("groups"))
    group <- read.csv("site-groups.csv")$group[scored]
    left <- group==test$index
    estimate <- function(i) gain(i[left[i]])-gain(i[!left[i]])
  } else if(kind=="calibration"){
    ref <- mean((if(binary) predict(full,earlier,type="response") else predict(full,earlier))-earlier$y)
    err <- pred(full)-v$y
    estimate <- function(i) mean(err[i])-ref
  } else {
    known <- which(allD[[2]]!="")
    n <- length(known)
    if(n-nrow(v)<10) return(unavailable("groups"))
    y <- allD[[2]][known]
    y <- if(binary) as.numeric(tolower(y) %in% c("yes","1","true","case")) else as.numeric(y)
    inc <- known %in% scored
    estimate <- function(i) mean(y[i[!inc[i]]])-mean(y[i[inc[i]]])
  }
  point <- estimate(seq_len(n))
  seed <- 871
  draws <- numeric(2400)
  for(b in seq_along(draws)){
    idx <- integer(n)
    for(t in seq_len(n)){
      seed <- (seed*16807)%%2147483647
      idx[t] <- 1+seed%%n
    }
    draws[b] <- estimate(idx)
  }
  draws <- sort(draws[is.finite(draws)])
  if(length(draws)<2376) return(unavailable("unstable"))
  tail <- floor(length(draws)*0.025/nrow(tests))
  low <- draws[1+tail]
  high <- draws[length(draws)-tail]
  if(high-low<=1e-12*max(1,abs(point))) return(unavailable("unstable"))
  directed <- test$sign*c(point,low,high)
  decision <- if(min(directed)>0) "Supported" else if(max(directed)<0) "Opposite direction" else "Inconclusive"
  data.frame(kind,estimate=point,low,high,decision)
}
write.csv(do.call(rbind,lapply(seq_len(nrow(tests)),function(i) run(tests[i,]))),"checks.csv",row.names=FALSE)
`
