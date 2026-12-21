# Rscript --vanilla benchmarks/institution_reference.R heart.zip output-directory
# Uses the four processed UCI Heart Disease files and survival::lung.
args <- commandArgs(trailingOnly=TRUE)
root <- args[2]
options(digits=15)
heart <- function(site) {
  con <- unz(args[1],paste0("processed.",site,".data"))
  on.exit(close(con))
  open(con,"r")
  x <- read.csv(con,header=FALSE,na.strings="?",col.names=paste0("v",1:14))
  stopifnot(ncol(x)==14,all(x$v14 %in% 0:4),all(x$v2 %in% 0:1))
  data.frame(disease=as.integer(x$v14>0),pulse=x$v8,age=x$v1,sex=x$v2,site=site)
}
# Freeze roles by source before using any outcomes. Preserve the source row order.
clinical <- list(heart("cleveland"),heart("hungarian"),rbind(heart("switzerland"),heart("va")))
stopifnot(identical(sapply(clinical,nrow),c(303L,294L,323L)))
d <- with(survival::lung,data.frame(rating=pat.karno,clinician=ph.karno,age,sex,site=inst))
stopifnot(nrow(d)==228,sum(is.na(d$site))==1)
d <- subset(d,!is.na(site))
lung <- list(subset(d,site>1 & site<12),subset(d,site>12),rbind(subset(d,site==1),subset(d,site==12)))

# Match only the published fold allocation. Fit both alternatives independently
# with base R's offset and slope formulas.
folds <- function(n) {
  order <- seq_len(n)
  state <- 1701
  for(i in n:2){
    state <- (state*16807) %% 2147483647
    j <- 1+state%%i
    order[c(i,j)] <- order[c(j,i)]
  }
  (order(order)-1) %% 5
}
benchmark <- function(name,files,binary){
  dir <- file.path(root,name)
  dir.create(dir,recursive=TRUE,showWarnings=FALSE)
  names(files) <- c("train","calibration","test")
  stopifnot(!anyDuplicated(unlist(lapply(files,function(x) unique(x$site)))))
  for(key in names(files)) write.csv(files[[key]],file.path(dir,paste0(key,".csv")),row.names=FALSE)
  data <- lapply(files,na.omit)
  fit <- if(binary) glm(disease~pulse+age+sex,data=data$train,family=binomial()) else
    lm(rating~clinician+age+sex,data=data$train)
  # glm predicts the linear predictor by default.
  calibration <- data.frame(y=data$calibration[[1]],x=predict(fit,data$calibration))
  candidate <- function(rows,scaled){
    formula <- if(scaled) y~x else y~offset(x)
    if(binary) glm(formula,data=rows,family=binomial()) else lm(formula,data=rows)
  }
  fold <- folds(nrow(calibration))
  errors <- sapply(c(FALSE,TRUE),function(scaled) sapply(0:4,function(k){
    held <- calibration[fold==k,]
    m <- candidate(calibration[fold!=k,],scaled)
    sum((held$y-predict(m,held,type="response"))^2)
  }))
  slopes <- sapply(0:4,function(k) coef(candidate(calibration[fold!=k,],TRUE))[2])
  scaled <- all(slopes>0) && coef(candidate(calibration,TRUE))[2]>0 &&
    sum(errors[,2]<errors[,1]*(1-1e-10))>=4 && sum(errors[,2])<sum(errors[,1])*(1-1e-10)
  locked <- candidate(calibration,scaled)
  test <- data$test
  y <- test[[1]]
  p <- predict(fit,test,type="response")
  q <- predict(locked,data.frame(x=predict(fit,test)),type="response")
  reporting <- function(k) {
    loss <- (y[k]-p[k])^2
    after <- (y[k]-q[k])^2
    metric <- function(e) if(binary) mean(e) else sqrt(mean(e))
    delta <- loss-after
    c(n=sum(k),score=metric(loss),baseline=metric((y[k]-mean(data$train[[1]]))^2),
      bias=mean(p[k]-y[k]),corrected=metric(after),newBias=mean(q[k]-y[k]),
      gain=mean(delta),se=sd(delta)/sqrt(length(delta)))
  }
  results <- rbind(pooled=reporting(rep(TRUE,nrow(test))),
    do.call(rbind,lapply(unique(test$site),function(site) reporting(test$site==site))))
  rownames(results)[-1] <- as.character(unique(test$site))
  cat(name,"complete",sapply(data,nrow),"of",sapply(files,nrow),"correction",coef(locked),"\n")
  print(results)
  write.csv(results,file.path(dir,"reference.csv"))
}
benchmark("heart",clinical,TRUE)
benchmark("lung",lung,FALSE)
