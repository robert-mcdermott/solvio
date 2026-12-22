import type { MixedPlan } from './mixed.ts'

// Only column positions and a bounded number enter the script, never labels.
export function mixedScript(p: MixedPlan) {
  const column = (i: number) => {
    if (!Number.isInteger(i) || i < 0 || i >= 100) throw Error('Invalid column')
    return 'd[[' + (i + 1) + ']]'
  }
  const site = p.site ? Number(p.site.slice(1)) : 0
  if (p.site && (!/^c[1-9]\d*$/.test(p.site) || site > 100)) throw Error('Invalid site column')
  const grouped = p.group !== -1
  const setup = `# Rscript --vanilla study.R original.csv${p.external ? ' validation.csv' : ''}    (or .tsv)
# Requires nlme. Use the same unchanged input and confirm group order.
path <- commandArgs(trailingOnly=TRUE)[1]
d <- read.table(path,header=TRUE,sep=if(grepl("\\\\.tsv$",path,ignore.case=TRUE)) "\\t" else ",",
  colClasses="character",na.strings=NULL,check.names=FALSE,comment.char="",quote='"',fileEncoding="UTF-8-BOM")
d[] <- lapply(d,trimws)
siteColumn <- ${site}\nif(siteColumn>0) trainingTable <- d
fields <- names(d)[c(${[p.subject, p.time, p.outcome, ...(grouped ? [p.group] : [])].map((i) => i + 1).join(',')})]
value <- ${column(p.outcome)}
value[tolower(value) %in% c("","na","n/a","null")] <- NA
arm <- ${grouped ? column(p.group) : 'rep("Overall",nrow(d))'}
x <- data.frame(id=factor(${column(p.subject)}),time=as.numeric(${column(p.time)}),y=as.numeric(value),
  arm=factor(arm,levels=sort(unique(arm),method="radix")))
stopifnot(!anyDuplicated(x[c("id","time")]),!anyNA(x$time),all(is.na(value)==is.na(x$y)))
`
  if (p.compare)
    return (
      setup +
      'extended <- ' +
      (p.investigate ? 'TRUE' : 'FALSE') +
      '\nshared <- ' +
      (p.sharedSchedule ? 'TRUE' : 'FALSE') +
      '\n' +
      trajectoryScript +
      (p.investigate ? checksScript : '') +
      (p.pool ? imputationScript : '') +
      (p.external ? externalScript : '') +
      (site ? siteScript : '')
    )
  return (
    setup +
    `visits <- sort(unique(x$time))
x$u <- (x$time-min(visits))/diff(range(visits))
x <- x[!is.na(x$y),]
fit <- nlme::lme(y ~ ${grouped ? 'u * arm' : 'u'},random= ~ 1 | id,data=x,method="REML")
print(summary(fit))
print(nlme::VarCorr(fit))
L <- model.matrix(~ ${grouped ? 'u * arm' : 'u'},data=expand.grid(u=c(0,1),arm=levels(x$arm)))
C <- L[seq(2,nrow(L),2),,drop=FALSE]-L[seq(1,nrow(L),2),,drop=FALSE]
if(nrow(C)==2) C <- rbind(C,C[2,]-C[1,])
est <- as.vector(C %*% nlme::fixef(fit))
half <- qnorm(.975)*sqrt(diag(C %*% vcov(fit) %*% t(C)))
print(data.frame(group=c(levels(x$arm),if(nlevels(x$arm)==2)"Second minus first"),
  change=est,lower=est-half,upper=est+half),digits=10)
coverage <- table(x$arm,factor(x$time,levels=visits))
print(coverage)
delta <- ${p.delta === null ? 'fit$sigma' : String(Number(p.delta))}
weight <- sum(1-coverage[,length(visits)]/coverage[,1])
target <- tail(est,1)
cat("Contrast",target,"SE",tail(half,1)/qnorm(.975),"Residual variance",fit$sigma^2,"\\n")
if(weight>0) cat("Scenario range",target+c(-1,1)*delta*weight,"Tipping shift",abs(target)/weight,"\\n")
`
  )
}

const trajectoryScript = String.raw`
allRows <- x
x <- x[!is.na(x$y),]
repeated <- function(x) min(tapply(x$id,x$arm,function(ids) sum(table(ids)>=2)))
compareFits <- function(x) {
span <- diff(range(x$time))
x$u <- 2*(x$time-min(x$time))/span-1
grouped <- nlevels(x$arm)==2
lo <- max(tapply(x$u,x$arm,min))
hi <- min(tapply(x$u,x$arm,max))
triples <- tapply(x$id,x$arm,function(id) sum(table(id)>=3))
distinct <- tapply(x$time,x$arm,function(t) length(unique(t)))
spec <- c("linear","quadratic","linearSlope","quadraticSlope")
if(extended) spec <- c(spec,"spline","splineSlope")
if(repeated(x)<8 || min(distinct)<3) return(NULL)
models <- list()
summaryRows <- list()
for(id in spec) {
  q <- startsWith(id,"quadratic")
  s <- endsWith(id,"Slope")
  if ((q && (min(triples)<5 || min(distinct)<4)) || (s && min(triples)<8)) {
    message(id, " withheld for insufficient visit support")
    next
  }
  fixed <- if(startsWith(id,"spline")) {
    if(min(triples)<8 || min(distinct)<5) next
    if(grouped) y~splines::ns(u,knots=c(-1/3,1/3),Boundary.knots=c(-1,1))*arm else
      y~splines::ns(u,knots=c(-1/3,1/3),Boundary.knots=c(-1,1))
  } else if (q) {
    if (grouped) y~(u+I(u^2))*arm else y~u+I(u^2)
  } else if (grouped) y~u*arm else y~u
  fit <- try(nlme::lme(fixed,random=if(s) ~u|id else ~1|id,data=x,method="ML",
           control=nlme::lmeControl(msMaxIter=300,msMaxEval=600)), silent=TRUE)
  if (inherits(fit,"try-error")) {message(id," did not converge"); next}
  D <- as.matrix(nlme::getVarCov(fit,type="random.effects"))
  if (any(abs(log(sqrt(diag(D))/fit$sigma))>7.95) ||
      (s && abs(cov2cor(D)[1,2])>tanh(3.8))) {
    message(id," boundary fit withheld")
    next
  }
  grid <- expand.grid(u=c(lo,hi),arm=levels(x$arm))
  L <- model.matrix(delete.response(terms(fixed)),grid)
  C <- L[2,]-L[1,]
  if(grouped) C <- L[4,]-L[3,]-C
  change <- sum(C*nlme::fixef(fit))
  se <- sqrt(drop(C %*% vcov(fit) %*% C))
  models[[id]] <- fit
  summaryRows[[id]] <- data.frame(model=id, parameters=attr(logLik(fit),"df"),
    aic=AIC(fit),change=change,se=se,noise=fit$sigma^2,
    slopeSD=if(s) sqrt(D[2,2])*2/span else 0)
}
if (!length(models)) return(NULL)
scores <- do.call(rbind,summaryRows)
eligible <- subset(scores,aic<=min(aic)+2)
winner <- eligible$model[order(eligible$parameters,eligible$aic)[1]]
list(models=models,winner=winner,scores=scores,span=span,origin=min(x$time),lo=lo,hi=hi)
}
main <- compareFits(x)
if(is.null(main)) stop("No supported models")
models <- main$models
scores <- main$scores
winner <- main$winner
span <- main$span
print(scores,digits=10)
for(i in seq_len(nrow(scores))) {
  values <- unlist(scores[i,c("aic","change","se","noise","slopeSD")])
  cat("Candidate",scores$model[i],sprintf("%.12g",values),"\n")
}
cat("Selected",winner,"\n")
print(summary(models[[winner]]))
# Keep participant-level output local. Slope deviations use the original time unit.
if(endsWith(winner,"Slope")) {
  deviations <- nlme::ranef(models[[winner]])$u*2/span
  cat("Range of participant slope deviations",range(deviations),"\n")
}
`
const checksScript = String.raw`
# Refit from scratch, holding out all visits for the same IDs together.
if(repeated(x)>=10) {
  folds <- integer(nrow(x))
  for(a in levels(x$arm)) {
    idx <- which(x$arm==a)
    ids <- as.character(x$id[idx])
    folds[idx] <- (match(ids,sort(unique(ids),method="radix"))-1) %% 5
  }
  losses <- list()
  for(k in 0:4) {
    training <- compareFits(x[folds!=k,])
    if(is.null(training)) next
    test <- x[folds==k,]
    test$u <- 2*(test$time-training$origin)/training$span-1
    for(id in names(training$models)) {
      fit <- training$models[[id]]
      X <- model.matrix(delete.response(terms(formula(fit))),test)
      error <- test$y-drop(X%*%nlme::fixef(fit))
      loss <- sum(tapply(error^2,test$id,mean),na.rm=TRUE)
      losses[[id]] <- c(losses[[id]],loss)
      if(id==training$winner) losses$automatic <- c(losses$automatic,loss)
    }
  }
  for(id in names(losses)) if(length(losses[[id]])==5)
    cat("Validation",id,sprintf("%.10g",sqrt(sum(losses[[id]])/length(unique(x$id)))),"\n")
}
# Reconstruct shift effects by GLS with the fitted covariance held fixed.
if(shared) {
  plan <- merge(unique(x[c("id","arm")]),unique(allRows["time"]),by=NULL)
  allRows <- merge(plan,allRows,all.x=TRUE)
}
fit <- models[[winner]]
fixed <- delete.response(terms(formula(fit)))
G <- as.matrix(nlme::getVarCov(fit,type="random.effects"))/fit$sigma^2
tracks <- list()
for(a in levels(x$arm)) {
  observed <- x[x$arm==a,]
  d <- subset(allRows,arm==a & time>=min(observed$time) & time<=max(observed$time))
  d$u <- 2*(d$time-main$origin)/main$span-1
  last <- tapply(observed$time,observed$id,max)[as.character(d$id)]
  flags <- cbind(gap=is.na(d$y)&d$time<last,terminal=is.na(d$y)&d$time>last)*1
  design <- function(u) {
    grid <- data.frame(u=u,arm=factor(a,levels=levels(x$arm)))
    model.matrix(fixed,grid)[,seq_len(length(nlme::fixef(fit))/nlevels(x$arm)),drop=FALSE]
  }
  X <- design(d$u)
  W <- X
  for(idx in split(seq_len(nrow(d)),droplevels(d$id))) {
    Z <- cbind(1,d$u[idx])[,seq_len(nrow(G)),drop=FALSE]
    W[idx,] <- X[idx,,drop=FALSE]-Z%*%solve(solve(G)+crossprod(Z),crossprod(Z,X[idx,,drop=FALSE]))
  }
  delta <- design(main$hi)-design(main$lo)
  weight <- delta %*% solve(crossprod(W,X),crossprod(W,flags))
  tracks[[a]] <- list(data=d,shift=drop(flags %*% sign(t(weight)))*fit$sigma)
  cat("ShiftWeights",sprintf("%.10g",weight),"\n")
}
`

const imputationScript = String.raw`
# Reproduce the conditional draws with the browser seed. Use nlme estimates,
# explicit participant covariance matrices and independent GLS equations.
if(any(vapply(tracks,function(t) anyNA(t$data$y),TRUE))) {
  state <- 2417
  uniform <- function() { state <<- (state*16807)%%2147483647; state/2147483647 }
  noise <- function(n) vapply(seq_len(n),function(i)
    sqrt(-2*log(uniform()))*cos(2*pi*uniform()),0)
  n <- nrow(x)
  p <- length(nlme::fixef(fit))
  k <- p/nlevels(x$arm)
  # Use the same column order for seeded normal draws in equivalent spline bases.
  basis <- function(u) {
    h <- function(t) pmax(0,u-t)^3/(1-t)
    if(k==4) cbind(1,u,h(-1)-h(1/3),h(-1/3)-h(1/3)) else
      if(k==3) cbind(1,u,u^2) else cbind(1,u)
  }
  contrast <- basis(main$hi)-basis(main$lo)
  arms <- lapply(levels(x$arm),function(a) {
    d <- tracks[[a]]$data
    direction <- if(a==tail(levels(x$arm),1)) 1 else -1
    people <- lapply(unique(as.character(allRows$id[allRows$arm==a])),function(id) {
      i <- which(d$id==id)
      i <- i[order(d$time[i])]
      X <- basis(d$u[i])
      Z <- X[,seq_len(nrow(G)),drop=FALSE]
      y <- d$y[i]-mean(x$y)
      obs <- !is.na(y)
      z <- Z[obs,,drop=FALSE]
      A <- X[obs,,drop=FALSE]
      post <- solve(solve(G)+crossprod(z))
      W <- A-z%*%post%*%crossprod(z,A)
      P <- solve(solve(G)+crossprod(Z))
      full <- X-Z%*%P%*%crossprod(Z,X)
      list(X=X,Z=Z,y=y,obs=obs,shift=direction*tracks[[a]]$shift[i],
        post=post,P=P,full=full,xx=crossprod(A,W),xy=crossprod(W,y[obs]))
    })
    sumOver <- function(fn) Reduce("+",lapply(people,fn))
    V <- solve(sumOver(function(r) r$xx))
    C <- solve(sumOver(function(r) crossprod(r$X,r$full)))
    list(people=people,V=V,C=C,beta=V%*%sumOver(function(r) r$xy),direction=direction)
  })
  N <- sum(vapply(tracks,function(t) nrow(t$data),0L))
  draws <- replicate(20,{
    sigma <- fit$sigma*sqrt(n/sum(noise(n-p)^2))
    change <- rss <- rep(0,3)
    variance <- 0
    for(a in arms) {
      beta <- a$beta+sigma*t(chol(a$V))%*%noise(k)
      xy <- matrix(0,k,3)
      for(r in a$people) {
        y <- r$y
        z <- r$Z[r$obs,,drop=FALSE]
        b <- r$post%*%crossprod(z,y[r$obs]-r$X[r$obs,,drop=FALSE]%*%beta)+
          sigma*t(chol(r$post))%*%noise(ncol(z))
        y[!r$obs] <- (r$X%*%beta+r$Z%*%b)[!r$obs]+sigma*noise(sum(!r$obs))
        Y <- cbind(y,y-r$shift,y+r$shift)
        xy <- xy+crossprod(r$full,Y)
        zy <- crossprod(r$Z,Y)
        rss <- rss+colSums(Y^2)-colSums(zy*(r$P%*%zy))
      }
      coef <- a$C%*%xy
      rss <- rss-colSums(xy*coef)
      variance <- variance+drop(contrast%*%a$C%*%t(contrast))
      change <- change+a$direction*drop(contrast%*%coef)
    }
    c(change,variance*rss/(N-p))
  })
  df <- length(unique(x$id))-p
  for(j in 1:3) {
    within <- mean(draws[j+3,])
    between <- var(draws[j,])
    total <- within+1.05*between
    fraction <- within/total
    nu <- 1/((df+3)/(fraction*df*(df+1))+(1-fraction)^2/19)
    estimate <- mean(draws[j,])
    ci <- estimate+c(-1,1)*qt(.975,nu)*sqrt(total)
    cat("Pooled",sprintf("%.10g",c(estimate,ci,within,between,nu)),"\n")
  }
}
`
const externalScript = String.raw`
# Score observed validation visits only. No participant effects or refitting.
path <- commandArgs(trailingOnly=TRUE)[2]
v <- read.table(path,header=TRUE,sep=if(grepl("\\.tsv$",path,ignore.case=TRUE)) "\t" else ",",
  colClasses="character",na.strings=NULL,check.names=FALSE,comment.char="",quote='"',fileEncoding="UTF-8-BOM")
if(siteColumn>0) {
  siteName <- names(v)[siteColumn]
  sites <- trimws(v[[siteColumn]])
  stopifnot(siteName %in% names(trainingTable),!siteName %in% fields,
    !any(tolower(sites) %in% tolower(trainingTable[[siteName]])),length(unique(sites)) %in% 2:12)
}
v <- lapply(v[fields],trimws)
v[[3]][tolower(v[[3]]) %in% c("","na","n/a","null")] <- NA
valid <- data.frame(id=tolower(v[[1]]),time=as.numeric(v[[2]]),y=as.numeric(v[[3]]),
  arm=factor(if(length(v)==4) v[[4]] else "Overall",levels=levels(x$arm)))
stopifnot(!anyNA(valid$arm),all(is.finite(valid$time)),all(is.na(v[[3]])==is.na(valid$y)),
  !any(valid$id %in% tolower(as.character(x$id))), !anyDuplicated(valid[c("id","time")]),
  !anyDuplicated(unique(valid[c("id","arm")])$id))
valid$u <- 2*(valid$time-main$origin)/span-1
for(a in levels(x$arm)) {
  limits <- range(x$time[x$arm==a])
  use <- subset(valid,arm==a & time>=limits[1] & time<=limits[2] & !is.na(y))
  err <- drop(model.matrix(fixed,use)%*%nlme::fixef(fit))-use$y
  average <- function(e) tapply(e,use$id,mean)
  bias <- average(err)
  stopifnot(length(bias)>=8)
  cat("External",sprintf("%.10g",c(sqrt(mean(average(err^2))),mean(average(abs(err))),
    mean(bias),qt(.975,length(bias)-1)*sd(bias)/sqrt(length(bias)))),"\n")
}
`

const siteScript = String.raw`
# Predict once. Calibrate only on participants at the other external sites.
valid$site <- sites
stopifnot(!anyDuplicated(unique(valid[c("id","site")])$id))
lo <- tapply(x$time,x$arm,min)[as.character(valid$arm)]
hi <- tapply(x$time,x$arm,max)[as.character(valid$arm)]
valid$err <- drop(model.matrix(fixed,valid)%*%nlme::fixef(fit))-valid$y
scored <- valid[!is.na(valid$y)&valid$time>=lo&valid$time<=hi,]
w <- prop.table(table(unique(x[c("id","arm")])$arm))
for(i in seq_along(unique(sites))) {
  s <- unique(sites)[i]
  a <- scored[scored$site==s,]
  b <- scored[scored$site!=s,]
  shift <- mean(tapply(b$err,b$id,mean))
  loss <- function(delta) tapply((a$err-delta)^2,a$id,mean)
  original <- loss(0)
  stopifnot(length(original)>=8)
  group <- tapply(as.numeric(a$arm),a$id,mean)
  standardized <- if(length(w)==2 && length(unique(group))==2 && min(table(group))>=8)
      sqrt(sum(as.numeric(w)*tapply(original,group,mean))) else NA_real_
  first <- a[order(a$time),]
  first <- first[!duplicated(first$id),]
  last <- tapply(valid$time[!is.na(valid$y)],valid$id[!is.na(valid$y)],max)
  terminal <- sum(valid$id %in% a$id & is.na(valid$y) & valid$time>last[valid$id])
  gaps <- names(original) %in% valid$id[is.na(valid$y)]
  cat("SiteGaps",i,sum(gaps),sprintf("%.10g",sum(original[gaps])),"\n")
  cat("SiteProfile",i,sprintf("%.10g",c(mean(first$y),mean(tapply(a$time,a$id,mean)),
      mean(a$y==trunc(a$y)),sum(sites==s & is.na(valid$y)),terminal,standardized)),"\n")
  for(fraction in c(1,.5)) {
    corrected <- loss(shift*fraction)
    paired <- corrected-original
    half <- qt(.975,length(paired)-1)*sd(paired)/sqrt(length(paired))
    cat("SiteCheck",i,sprintf("%.10g",c(fraction,shift*fraction,sqrt(mean(original)),
      sqrt(mean(corrected)),mean(paired),half)),"\n")
  }
}
`
