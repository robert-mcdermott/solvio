# Independent references for the public chat journeys. Horizons are fixed on deletion.
options(digits = 16)
kind <- commandArgs(trailingOnly = TRUE)[1]
if (kind == "survival") {
  library(survival)
  for (d in split(survival::lung, survival::lung$sex)) {
    for (horizon in c(327, 654)) {
      restricted <- function(rows) {
        fit <- survfit(Surv(time, status == 2) ~ 1, data = rows)
        unname(summary(fit, rmean = horizon)$table["rmean"])
      }
      n <- nrow(d)
      omitted <- vapply(seq_len(n), function(i) restricted(d[-i, ]), numeric(1))
      cat(restricted(d), var(omitted) * (n - 1)^2 / n, "\n")
    }
  }
} else if (kind == "longitudinal") {
  people <- split(nlme::Orthodont, nlme::Orthodont$Subject)
  slopes <- vapply(people, function(d) coef(lm(distance ~ age, d))[2] * 6, numeric(1))
  paired <- vapply(people, function(d)
    d$distance[d$age == 14] - d$distance[d$age == 8], numeric(1))
  for (v in list(slopes, paired)) cat(mean(v), var(v), qt(.975, length(v)-1), "\n")
} else stop("Unknown reference")
