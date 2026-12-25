# Independent reference calculations for site-specific and leave-one-site-out fits.
args <- commandArgs(trailingOnly=TRUE)
stopifnot(length(args)==2)
setwd(args[1])
family <- args[2]
ratio <- family %in% c("cox","logistic")
if (family == "cox") {
  library(survival)
  first <- subset(cgd, enum == 1)
  stopifnot(!anyDuplicated(first$id), all(first$tstart == 0))
  d <- with(first, data.frame(follow_up_days=tstop, serious_infection=status,
            interferon_gamma=as.integer(treat=="rIFN-g"), age=age, center=center))
  fit <- function(d) coxph(Surv(follow_up_days,serious_infection) ~ interferon_gamma + age,
                            data=d,ties="breslow")
  term <- "interferon_gamma"
} else {
  set.seed(740)
  site <- rep(1:5,each=90)
  dose <- rnorm(length(site))
  age <- sample(20:70,length(site),replace=TRUE)
  score <- c(-1.2,0.4,0.35,0.12,0.1)[site]*dose + (age-45)*0.02 + rnorm(length(site))
  if (family=="logistic") score <- rbinom(length(site),1,plogis(score))
  age[seq(5,length(site),13)] <- NA
  d <- data.frame(score,dose,age,hospital=paste0("hidden-",site))
  if (family=="repeated") d$participant_id <- rep(1:150,each=3)
  fit <- if (family=="logistic") function(d) glm(score~dose+age,binomial(),d,control=glm.control(epsilon=1e-12)) else function(d) lm(score~dose+age,d)
  term <- "dose"
}
if (family == "cox") {
  cut <- median(d$follow_up_days[d$serious_infection==1])
  early <- transform(d, serious_infection=serious_infection*(follow_up_days<=cut),
                     follow_up_days=pmin(follow_up_days,cut))
  later <- subset(d,follow_up_days>cut)
  periods <- t(sapply(list(early,later), function(rows) {
    m <- fit(rows)
    exp(c(coef(m)[[term]],confint(m)[term,]))
  }))
  colnames(periods) <- c("value","low","high")
  write.csv(periods, "periods.csv", row.names=FALSE)
}
write.csv(d,"cohort.csv",row.names=FALSE,na="")
key <- if (family=="cox") "center" else "hospital"
site <- d[[key]]
all_records <- d
d <- na.omit(d)
estimate <- function(d, crude=FALSE) {
  if (nrow(d)<12 || (family=="cox" && sum(d$serious_infection)<5)) return(rep(NA,4))
  model <- if (!crude) fit(d) else switch(family,
    cox=coxph(Surv(follow_up_days,serious_infection)~interferon_gamma,data=d,ties="breslow"),
    logistic=glm(score~dose,binomial(),d,control=glm.control(epsilon=1e-12)),
    lm(score~dose,d))
  v <- if (family=="repeated") sandwich::vcovCL(model,cluster=d$participant_id,type="HC1") else vcov(model)
  # glm's stored QR can use the preceding iteration's weights. Evaluate information
  # at the converged probabilities before comparing interval limits and weights.
  if (family=="logistic") {
    x <- model.matrix(model)
    prob <- fitted(model)
    v <- solve(crossprod(x, x*(prob*(1-prob))))
  }
  df <- if (family=="repeated") length(unique(d$participant_id))-1 else df.residual(model)
  se <- sqrt(v[term,term])
  bounds <- unname(coef(model)[term])+c(0,-1,1)*se*(if (ratio) qnorm(.975) else qt(.975,df))
  c(if (ratio) exp(bounds) else bounds,se)
}
rows <- t(sapply(unique(site),function(id) {
  at <- d[[key]]==id
  full <- all_records[site==id,]
  c(sum(at),estimate(d[at,]),estimate(d[!at,]),estimate(d[at,],TRUE),estimate(full,TRUE),
    nrow(full),sum(is.na(full$age)),median(d$age[at]))
}))
colnames(rows) <- c("used",paste0("local",1:4),paste0("omitted",1:4),paste0("crude",1:4),
                   paste0("inclusive",1:4),"available","missing","median")
write.csv(rows,"fits.csv",row.names=FALSE,na="")
eligible <- rows[!is.na(rows[,2]),,drop=FALSE]
if(nrow(eligible)>1) {
  y <- if (ratio) log(eligible[,2]) else eligible[,2]
  w <- 1/eligible[,5]^2
  q <- sum(w*(y-weighted.mean(y,w))^2)
  df <- length(w)-1
  write.csv(data.frame(q,df,p=pchisq(q,df,lower.tail=FALSE),i2=100*max(0,1-df/q)),
            "heterogeneity.csv",row.names=FALSE)
}
