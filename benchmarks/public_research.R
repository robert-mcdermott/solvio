# Generate the browser inputs and independent R estimates. No model or network.
suppressPackageStartupMessages(library(survival))
out <- commandArgs(trailingOnly = TRUE)[1]
stopifnot(dir.exists(out))
write.csv(datasets::sleep, file.path(out, "sleep.csv"), row.names = FALSE)
air <- datasets::airquality
write.csv(air, file.path(out, "air-full.csv"), row.names = FALSE)
write.csv(data.frame("Daily high temperature (°F)" = air$Temp, "Afternoon ozone (ppb)" = air$Ozone,
  check.names = FALSE), file.path(out, "air.csv"), row.names = FALSE, fileEncoding = "UTF-8")
observed <- air[complete.cases(air[c("Temp", "Ozone")]), ]
# Row keys check uniqueness in this one-row-per-participant dataset. No other
# baseline variables or investigator identifiers enter the browser.
trial <- with(survival::veteran, data.frame(
  id = seq_along(time), time, status, arm = ifelse(trt == 1, "Standard", "Test")
))
write.csv(trial, file.path(out, "trial.csv"), row.names = FALSE)
km <- survfit(Surv(time, status) ~ arm, trial, conf.type = "log-log")
lr <- survdiff(Surv(time, status) ~ arm, trial)
curves <- lapply(seq_along(km$strata), function(i) {
  group <- km[i]
  list(
    name = sub("^arm=", "", names(km$strata)[i]),
    first = group$time[which(group$surv <= 0.5 + 8 * .Machine$double.eps)[1]],
    midpoint = unname(quantile(group, probs = 0.5, conf.int = FALSE)),
    steps = data.frame(time = group$time, risk = group$n.risk, events = group$n.event,
      censored = group$n.censor, survival = group$surv, lower = group$lower, upper = group$upper)
  )
})
jsonlite::write_json(list(
  R = R.version.string, survival = as.character(packageVersion("survival")),
  complete = nrow(observed), excluded = nrow(air) - nrow(observed),
  pearson = with(observed, cor(Temp, Ozone)),
  spearman = with(observed, cor(Temp, Ozone, method = "spearman")),
  curves = curves, statistic = lr$chisq, p = lr$pvalue
), file.path(out, "reference.json"), digits = NA, auto_unbox = TRUE)
