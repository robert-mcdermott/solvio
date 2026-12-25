# Public inputs and independent reference fits. No Solvio output is used here.
args <- commandArgs(trailingOnly = TRUE)
stopifnot(length(args) == 1L || (length(args) == 2L && args[2] == "extended"))
dir.create(args[1], recursive = TRUE, showWarnings = FALSE)
write_case <- function(name, data, fit, term, covariance=vcov(fit), df=df.residual(fit)) {
  path <- function(suffix) file.path(args[1], paste0(name, suffix, ".csv"))
  write.csv(data, path(""), row.names = FALSE, na = "")
  beta <- coef(fit)[[term]]
  se <- sqrt(covariance[term,term])
  ratio <- inherits(fit, c("glm", "coxph"))
  critical <- if (ratio) qnorm(.975) else qt(.975, df)
  estimate <- beta + c(0,-1,1)*critical*se
  if (ratio) estimate <- exp(estimate)
  used <- if (inherits(fit, "coxph")) fit$n else nobs(fit)
  write.csv(data.frame(used=used, missing=nrow(data)-used,
                       value=estimate[1],low=estimate[2],high=estimate[3]),
            path("-reference"), row.names=FALSE)
}

births <- with(MASS::birthwt, data.frame(low_birth_weight=low, smoking=smoke, maternal_age=age))
write_case("births",births,glm(low_birth_weight ~ smoking + maternal_age, family=binomial(),data=births),"smoking")
air <- with(datasets::airquality, data.frame(ozone=Ozone,temperature=Temp,wind_speed=Wind))
write_case("air",air,lm(ozone ~ temperature + wind_speed,data=air),"temperature")

complete_air <- na.omit(air)
knot <- median(complete_air$wind_speed)
bend <- lm(ozone ~ temperature + wind_speed + I(pmax(0, wind_speed-knot)), complete_air)
write.csv(data.frame(value=coef(bend)[["temperature"]],
                     low=confint(bend)["temperature",1], high=confint(bend)["temperature",2]),
          file.path(args[1], "air-bend.csv"), row.names=FALSE)

# The original two cases do not require survival or sandwich.
if (length(args) > 1L) {
  library(survival)
  liver <- with(pbc, data.frame(follow_up_days=time, death=as.integer(status == 2),
                                bilirubin=bili, age=age))
  fit <- coxph(Surv(follow_up_days, death) ~ bilirubin + age, liver, ties="breslow")
  write_case("liver", liver, fit, "bilirubin")

  spruce <- with(MASS::Sitka, data.frame(tree_id=tree, tree_size=size,
                                        ozone=as.integer(treat == "ozone"), day=Time))
  fit <- lm(tree_size ~ ozone + day, spruce)
  clusters <- length(unique(spruce$tree_id))
  write_case("spruce", spruce, fit, "ozone",
             sandwich::vcovCL(fit, cluster=spruce$tree_id, type="HC1"), clusters-1)

  # Collapse to first event or censoring before fitting. Keep centers in R for sensitivity only.
  first <- subset(cgd, enum == 1)
  stopifnot(!anyDuplicated(first$id), all(first$tstart == 0), nrow(first) == length(unique(cgd$id)))
  sites <- with(first, data.frame(follow_up_days=tstop, serious_infection=status,
                                 interferon_gamma=as.integer(treat == "rIFN-g"), age=age))
  site_fit <- function(d) coxph(Surv(follow_up_days, serious_infection) ~ interferon_gamma + age,
                                data=d, ties="breslow")
  write_case("sites", sites, site_fit(sites), "interferon_gamma")
  centers <- unique(first$center)
  held <- vapply(centers, function(i) {
    exp(coef(site_fit(sites[first$center != i, ]))[["interferon_gamma"]])
  }, numeric(1))
  stopifnot(length(held) == 13, all(is.finite(held)))
  write.csv(data.frame(omission=seq_along(held), hazard_ratio=held),
            file.path(args[1], "sites-omissions.csv"), row.names=FALSE)
}
