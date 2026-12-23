# Generate two disjoint public study tables. IDs are local to each study.
# Pass "late" to change the censoring assumption for later recorded deaths.
library(survival)
late <- "late" %in% commandArgs(trailingOnly=TRUE)
training <- within(rotterdam, {
  id <- paste0("R", pid)
  time_days <- pmin(rtime, dtime)
  event <- as.integer((recur == 1 & rtime <= dtime) | (death == 1 & dtime <= rtime))
  if (late) {
    changed <- recur == 0 & death == 1 & dtime > rtime
    time_days[changed] <- dtime[changed]
    event[changed] <- 1
  }
})
training <- training[c("id", "time_days", "event", "nodes", "age")]
validation <- with(gbsg, data.frame(age, id=paste0("G", pid), nodes, event=status, time_days=rfstime))
write.csv(training, "training.csv", row.names=FALSE)
write.csv(validation, "validation.csv", row.names=FALSE)

# Reference calculations independent of both the browser and downloaded R script.
forms <- list(~nodes+age, ~nodes, ~log1p(nodes)+age)
if ("age-first" %in% commandArgs(trailingOnly=TRUE))
  forms <- list(~age+nodes, ~age, ~age+log1p(nodes))
fits <- lapply(forms, function(form) coxph(update(form, Surv(time_days, event) ~ .),
                                         training, ties="breslow"))
risk <- function(model) {
  s <- survfit(model, newdata=validation)
  mean(1 - summary(s, times=1095)$surv)
}
scores <- sapply(fits, predict, newdata=validation, type="lp")
g <- concordance(Surv(time_days,event) ~ scores[,1] + scores[,2] + scores[,3],
                 data=validation, reverse=TRUE)
obs <- summary(survfit(Surv(time_days,event)~1,validation), times=1095)
options(digits=16)
for(i in seq_along(fits)){
  calibration <- coxph(Surv(time_days,event) ~ scores[,i],validation,ties="breslow")
  cat(concordance(fits[[i]])$concordance, g$concordance[i],
      sqrt(g$var[i,i]), sqrt(g$var[i,i]+g$var[1,1]-2*g$var[i,1]),
      coef(calibration),sqrt(vcov(calibration)),risk(fits[[i]]),1-obs$surv,"\n")
}
