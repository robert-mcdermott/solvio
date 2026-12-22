# Public inputs and independent reference fits. No Solvio output is used here.
args <- commandArgs(trailingOnly = TRUE)
stopifnot(length(args) == 1L)
dir.create(args[1], recursive = TRUE, showWarnings = FALSE)
write_case <- function(name, data, fit, term) {
  path <- function(suffix) file.path(args[1], paste0(name, suffix, ".csv"))
  write.csv(data, path(""), row.names = FALSE, na = "")
  beta <- coef(fit)[[term]]
  se <- sqrt(vcov(fit)[term,term])
  logistic <- inherits(fit,"glm")
  critical <- if (logistic) qnorm(.975) else qt(.975, df.residual(fit))
  estimate <- beta + c(0,-1,1)*critical*se
  if (logistic) estimate <- exp(estimate)
  write.csv(data.frame(used=nobs(fit), missing=nrow(data)-nobs(fit),
                       value=estimate[1],low=estimate[2],high=estimate[3]),
            path("-reference"), row.names=FALSE)
}

births <- with(MASS::birthwt, data.frame(low_birth_weight=low, smoking=smoke, maternal_age=age))
write_case("births",births,glm(low_birth_weight ~ smoking + maternal_age, family=binomial(),data=births),"smoking")
air <- with(datasets::airquality, data.frame(ozone=Ozone,temperature=Temp,wind_speed=Wind))
write_case("air",air,lm(ozone ~ temperature + wind_speed,data=air),"temperature")
