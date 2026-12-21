# Rscript --vanilla benchmarks/temporal_reference.R output-directory
# Temporal holdout for score prediction, independent of Solvio's fitting code.
root <- commandArgs(trailingOnly=TRUE)[1]
dir.create(root, recursive=TRUE, showWarnings=FALSE)
options(digits=15)
d <- survival::flchain
rows <- d[c("kappa","creatinine","age","sex")]
parts <- list(train=rows[d$sample.yr<=1996,], calibration=rows[d$sample.yr==1997,],
              test=rows[d$sample.yr>=1998,])
stopifnot(sum(sapply(parts,nrow))==nrow(d))
for(k in names(parts)) write.csv(parts[[k]],file.path(root,paste0(k,".csv")),row.names=FALSE)
training <- na.omit(parts$train)
cal <- na.omit(parts$calibration)
original <- lm(kappa ~ creatinine+age+sex,training)
models <- list(primary=lm(kappa ~ creatinine,training),
               quadratic=update(original,.~.+I(creatinine^2)),
               interaction=update(original,.~.+creatinine:age))
errors <- function(fit,rows) (rows$kappa-predict(fit,newdata=rows))^2
scores <- sapply(models,function(fit) sqrt(mean(errors(fit,cal))))
choice <- names(which.min(scores))
# The test outcomes play no role above.
test <- na.omit(parts$test)
base <- errors(original,test)
after <- errors(models[[choice]],test)
extra <- subset(parts$test,is.na(creatinine) & !is.na(kappa))
fill <- function(f) errors(original,transform(extra,creatinine=f(training$creatinine)))
med <- fill(median)
avg <- fill(mean)
paired <- function(x) c(gain=mean(x),margin=1.96*sd(x)/sqrt(length(x)))
output <- data.frame(choice=choice,train=nrow(training),calibration=nrow(cal),n=nrow(test),
                     original=sqrt(mean(base)),alternative=sqrt(mean(after)),
                     as.list(paired(base-after)),missing=nrow(extra),
                     median=sqrt(mean(med)),average=sqrt(mean(avg)),
                     constant=sqrt(mean((extra$kappa-mean(training$kappa))^2)),
                     extraGain=mean(avg-med),extraMargin=unname(paired(avg-med)[2]))
print(scores)
print(output)
write.csv(output,file.path(root,"reference.csv"),row.names=FALSE)
