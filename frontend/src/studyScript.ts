import type { Strategies } from './generalization.ts'
import { targets } from './patternChecks.ts'
import type { ExploreFigure } from './exploration.ts'
import type { InquiryPlan } from './exploratoryGoal.ts'
import { index, type Plan } from './dataPlans.ts'
import type { RegressionPlan } from './regressionPlan.ts'
import type { StudyMethod } from './studyAnalysis.ts'

// Only validated column positions enter code. File names, labels and data never do.
export function studyScript(plan: Plan, method: StudyMethod) {
  const cols = [index(plan.x) + 1, index(plan.y ?? '') + 1]
  const group = method !== 'correlation'
  const commands = group
    ? [
        'labs <- unique(d[[2]][!is.na(d[[2]])])',
        'by_group <- split(x, factor(y, levels = labs))',
        'print(lapply(by_group, function(z) c(n=length(z), mean=mean(z), sd=sd(z))))',
        ...(method === 'welch'
          ? [
              'stopifnot(length(labs) == 2L)',
              'print(t.test(by_group[[2]], by_group[[1]], var.equal=FALSE, conf.level=0.95))',
            ]
          : []),
        'boxplot(by_group, range=0, ylab=names(d)[1])',
      ]
    : [
        'print(c(pearson=cor(x,y), spearman=cor(x,y,method="spearman")))',
        'plot(x,y,xlab=names(d)[1],ylab=names(d)[2])',
      ]
  return [
    ...readScript(cols),
    'x <- as.numeric(d[[1]][ok])',
    group ? 'y <- d[[2]][ok]' : 'y <- as.numeric(d[[2]][ok])',
    ...commands,
    '',
  ].join('\n')
}

function readScript(cols: number[]) {
  if (cols.some((n) => !Number.isInteger(n) || n < 1 || n > 100)) throw Error('Invalid columns.')
  return [
    '# Rscript study.R original.csv   (or original.tsv)',
    '# Recalculate estimates on complete rows. Graph styling and quartile conventions can differ.',
    'path <- commandArgs(trailingOnly=TRUE)[1]',
    'sep <- if (endsWith(tolower(path), ".tsv")) "\\t" else ","',
    'd <- read.table(path, header=TRUE, sep=sep, quote=\'"\', comment.char="",',
    '                colClasses="character", na.strings=NULL, check.names=FALSE, fileEncoding="UTF-8-BOM")',
    'd <- d[c(' + cols.join(',') + ')]',
    'd[] <- lapply(d, function(v) {',
    '  v <- trimws(v)',
    '  v[toupper(v) %in% c("", "NA", "N/A", "NULL")] <- NA_character_',
    '  v',
    '})',
    'ok <- complete.cases(d)',
    'print(c(included=sum(ok), excluded=sum(!ok)))',
  ]
}

function encodeColumns(plan: RegressionPlan) {
  return [
    'print(names(d))',
    'for (j in seq_along(d)) {',
    '  v <- d[[j]]',
    '  labs <- unique(v[!is.na(v)])',
    ...(plan.event !== undefined ? ['  if (j == 1L) stopifnot(length(labs) == 2L)'] : []),
    '  if (length(labs) == 2L) {',
    '    positive <- if (j == 1L) ' + (plan.event === 0 ? '1' : '2') + ' else 2',
    '    print(c(variable=names(d)[j], level=labs[positive], reference=labs[3-positive]))',
    '    d[[j]] <- as.numeric(v == labs[positive])',
    '  } else d[[j]] <- as.numeric(v)',
    '}',
    'names(d) <- c("outcome","primary",if(ncol(d)>2) paste0("cov",seq_len(ncol(d)-2)))',
  ]
}

function patternScript(plan: RegressionPlan) {
  const family = targets(plan.patterns!, plan.adjust.length)
  return `# Exploratory conditional effects. Binary models use log odds throughout this section.
binary <- ${plan.event !== undefined ? 'TRUE' : 'FALSE'}
targets <- c(${family.join(',')})
small <- function(y, n) length(y)<n || (binary && min(sum(y),sum(1-y))<5)
support <- function(z, j) {
  x <- z$primary
  y <- z$outcome
  m <- z[[j+2]]
  grouped <- two[j+2]
  stopifnot(j!=0 || !two[2], !small(y,30),
            !binary || min(sum(y),sum(1-y)) >= 5*ncol(z))
  anchors <- if (grouped) 0:1 else quantile(m,c(.25,.75),names=FALSE)
  if (!grouped) stopifnot(length(unique(m))>=5,diff(anchors)>0)
  if (j>0 && (grouped || two[2])) {
    g <- if (grouped) m else x
    v <- if (grouped) x else m
    ranges <- sapply(0:1,function(k) {
      stopifnot(!small(y[g==k],10))
      if (grouped && two[2]) {
        for (b in 0:1) stopifnot(!small(y[g==k & v==b],5))
      } else stopifnot(length(unique(v[g==k]))>=3)
      range(v[g==k])
    })
    lo <- max(ranges[1,])
    hi <- min(ranges[2,])
    stopifnot(lo < hi)
    if (two[2] && !grouped) stopifnot(all(anchors>=lo & anchors<=hi))
  }
  anchors
}
check <- function(z, j) {
  anchors <- support(z,j)
  x <- z$primary
  m <- z[[j+2]]
  at <- function(a) {
    z$extra <- if (j==0) (x-a)^2 else (x-mean(x))*(m-a)
    model <- fit(z)
    stopifnot(!anyNA(coef(model)))
    if (binary) stopifnot(model$converged,!model$boundary)
    tab <- coef(summary(model))
    ci <- if (binary) confint.default(model) else confint(model)
    c(beta=tab["extra",1],lower=ci["extra",1],upper=ci["extra",2],
      p=tab["extra",4],at=a,effect=tab[2,1],lo=ci[2,1],hi=ci[2,2])
  }
  result <- rbind(at(anchors[1]),at(anchors[2]))
  change <- result[1,"beta"] * diff(anchors) * ifelse(j==0,2,1)
  stopifnot(abs(diff(result[,"effect"])-change)<=max(1e-7,1e-6*abs(change)))
  result
}
familyCheck <- function(z, eligible=rep(TRUE,length(targets))) {
  results <- lapply(seq_along(targets), function(i) {
    if (eligible[i]) tryCatch(check(z,targets[i]),error=function(e) NULL)
  })
  raw <- vapply(results, function(v) if(is.null(v)) NA_real_ else v[1,"p"], numeric(1))
  holm <- p.adjust(raw,"holm",n=length(targets))
  for (i in seq_along(results)) {
    cat(if(targets[i]==0) "Quadratic" else paste("Interaction cov",targets[i]),": ")
    if (is.null(results[[i]])) cat("withheld",intToUtf8(10)) else {
      cat("Holm",holm[i],intToUtf8(10))
      print(results[[i]])
    }
  }
  is.finite(raw)
}
options(digits=12)
eligible <- familyCheck(d)
cat("After omitting maximum Cook's distance",intToUtf8(10))
invisible(familyCheck(d[-which.max(cook),,drop=FALSE],eligible))`
}

// Keep this fixed design and row permutation in sync with modelRefinement.ts.
const refinementScript = `# Joint fit and internal validation. Every model keeps all main effects.
active <- targets[targets!=0 | !two[2]]
jointFit <- function(train, test=NULL) {
  slopes <- ncol(train)-1+length(active)
  stopifnot(length(active)>0, nrow(train)>=5*(slopes+1),
    !binary || min(sum(train$outcome),sum(1-train$outcome))>=5*slopes)
  for (j in active) support(train,j)
  means <- colMeans(train)
  extend <- function(z) {
    for (j in active) z[[paste0("extra",j)]] <-
      (z$primary-means[2])*(z[[j+2]]-means[j+2])
    z
  }
  augmented <- extend(train)
  keys <- paste0("extra",active)
  checked <- function(z) {
    model <- fit(z)
    stopifnot(!anyNA(coef(model)), max(hatvalues(model))<1-1e-10)
    if (binary) stopifnot(model$converged,!model$boundary,
      min(fitted(model)*(1-fitted(model)))>=1e-14)
    model
  }
  model <- checked(augmented)
  if (is.null(test)) {
    tab <- coef(summary(model))[keys,,drop=FALSE]
    ci <- if (binary) confint.default(model) else confint(model)
    return(cbind(tab,ci[keys,,drop=FALSE],adjusted=p.adjust(tab[,4],"holm",n=length(targets))))
  }
  held <- extend(test)
  loss <- function(m) mean((test$outcome-predict(m,newdata=held,type="response"))^2)
  omitted <- vapply(keys,function(key) loss(checked(augmented[names(augmented)!=key])),numeric(1))
  c(n=nrow(test),base=loss(checked(train)),joint=loss(model),omitted)
}
validate <- function(d) {
  seed <- 1701
  order <- seq_len(nrow(d))
  for (i in length(order):2) {
    seed <- (seed*16807) %% 2147483647
    j <- 1 + seed %% i
    order[c(i,j)] <- order[c(j,i)]
  }
  fold <- integer(length(order))
  fold[order] <- (seq_along(order)-1) %% 5
  errors <- t(vapply(0:4,function(k) jointFit(d[fold!=k,],d[fold==k,]),numeric(3+length(active))))
  stopifnot(all(is.finite(errors)))
  pooled <- colSums(errors[,-1,drop=FALSE]*errors[,1])/nrow(d)
  if (!binary) pooled <- sqrt(pooled)
  cat("Per-fold mean squared errors",intToUtf8(10))
  print(errors)
  cat("Held-out",if(binary) "Brier" else "RMSE",pooled,intToUtf8(10))
}
joint <- tryCatch(jointFit(d),error=function(e) NULL)
if (is.null(joint)) {
  print("Joint model withheld")
} else {
  print(joint)
  tryCatch(validate(d),error=function(e) print("Held-out comparison withheld"))
}`

function comparisonScript(cols: number[], plan: RegressionPlan) {
  const binary = plan.event !== undefined
  return [
    ...readScript(cols),
    ...encodeColumns(plan),
    ...(plan.patterns
      ? ['two <- vapply(d, function(v) length(unique(v[!is.na(v)]))==2L,logical(1))']
      : []),
    'pairs <- d[complete.cases(d[1:2]),1:2,drop=FALSE]',
    'd <- d[ok,,drop=FALSE]',
    'stopifnot(all(complete.cases(d)))',
    binary
      ? 'fit <- function(dat) glm(outcome ~ ., data=dat, family=binomial(), control=glm.control(epsilon=1e-14))'
      : 'fit <- function(dat) lm(outcome ~ ., data=dat)',
    'effect <- function(m) {',
    '  stopifnot(!anyNA(coef(m)))',
    ...(binary
      ? [
          '  stopifnot(m$converged, !m$boundary)',
          '  exp(c(estimate=unname(coef(m)[2]),confint.default(m)[2,]))',
        ]
      : ['  c(estimate=unname(coef(m)[2]),confint(m)[2,])']),
    '}',
    'full <- fit(d)',
    'common <- function(m) c(effect(m),deltaAIC=AIC(m)-AIC(full))',
    'print(rbind(adjusted=common(full),unadjusted=common(fit(d[1:2]))))',
    'for (j in 3:ncol(d)) {',
    '  print(names(d)[j])',
    '  print(c(predictorR=cor(d[[j]],d$primary), outcomeR=cor(d[[j]],d$outcome)))',
    '  print(rbind(add=common(fit(d[c(1,2,j)])),omit=common(fit(d[-j]))))',
    '}',
    'if(nrow(pairs)>nrow(d)) print(try(c(allPairs=nrow(pairs), effect(fit(pairs)))))',
    'print(diag(solve(cor(d[-1])))) # VIF',
    'cook <- cooks.distance(full)',
    'print(c(maxCook=max(cook),flagged=sum(cook>4/nrow(d))))',
    'print(try(c(deletion=nrow(d)-1, effect(fit(d[-which.max(cook),,drop=FALSE])))))',
    ...(binary
      ? ['print(c(events=sum(d$outcome), Brier=mean((d$outcome-fitted(full))^2)))']
      : [
          'print(summary(full)$adj.r.squared)',
          'W <- backsolve(qr.R(full$qr), t(qr.Q(full$qr)))',
          'hc3 <- sqrt(sum((W[2,]*resid(full)/(1-hatvalues(full)))^2))',
          'print(coef(full)[2]+c(-1,1)*qt(.975,df.residual(full))*hc3)',
        ]),
    ...(plan.patterns ? [patternScript(plan)] : []),
    ...(plan.refine ? [refinementScript] : []),
    '',
  ].join('\n')
}

function trainingScript(plan: RegressionPlan) {
  const cols = [plan.outcome, plan.exposure, ...plan.adjust].map((k) => index(k) + 1)
  if (plan.pool) return [
    ...readScript(cols).filter(line=>!line.startsWith('# Recalculate') && !line.startsWith('print(c(included')),
    ...encodeColumns(plan),
    'binary <- '+(plan.event===undefined?'FALSE':'TRUE'),
    pooledScript,
  ].join('\n')
  if (plan.investigation) return comparisonScript(cols, plan)
  if (plan.event !== undefined)
    return [
      ...readScript(cols),
      ...encodeColumns(plan),
      'd <- d[ok,,drop=FALSE]',
      'stopifnot(all(complete.cases(d)))',
      'fit <- glm(outcome ~ ., data=d, family=binomial(), control=glm.control(epsilon=1e-12))',
      'odds <- function(m) {',
      '  stopifnot(m$converged, !m$boundary, !anyNA(coef(m)))',
      '  exp(cbind(OR=coef(m),confint.default(m)))[-1,,drop=FALSE]',
      '}',
      'print(odds(fit))',
      'print(diag(solve(cor(d[-1])))) # VIF',
      'cook <- cooks.distance(fit)',
      'print(c(events=sum(d$outcome),deviance=deviance(fit),Brier=mean((d$outcome-fitted(fit))^2),',
      '        maxHat=max(hatvalues(fit)),maxCook=max(cook),flagged=sum(cook>4/nrow(d))))',
      'if(ncol(d)>2) print(odds(update(fit, outcome ~ primary)))',
      'print(try(odds(update(fit, data=d[-which.max(cook),,drop=FALSE]))))',
      '',
    ].join('\n')
  return [
    ...readScript(cols),
    '# First observed level is the reference for binary predictors.',
    'print(names(d))',
    'd[] <- lapply(d, function(v) {',
    '  levels <- unique(v[!is.na(v)])',
    '  if (length(levels) == 2) return(as.numeric(v == levels[2]))',
    '  as.numeric(v)',
    '})',
    'names(d) <- c("outcome","primary",paste0("cov",seq_len(ncol(d)-2)))',
    'd <- d[ok,,drop=FALSE]',
    'stopifnot(all(complete.cases(d)))',
    'fit <- lm(outcome ~ ., d)',
    'print(summary(fit))',
    'print(confint(fit))',
    'print(diag(solve(cor(d[-1])))) # VIF',
    'h <- hatvalues(fit)',
    'cook <- cooks.distance(fit)',
    'print(c(maxHat=max(h), maxCook=max(cook), flagged=sum(cook > 4/nrow(d))))',
    'Q <- qr.Q(fit$qr)',
    'W <- backsolve(qr.R(fit$qr), t(Q))',
    'hc3 <- sqrt(sum((W[2,]*resid(fit)/(1-h))^2))',
    'print(coef(fit)[2]+c(-1,1)*qt(.975,df.residual(fit))*hc3)',
    'effect <- function(m) c(estimate=unname(coef(m)[2]),confint(m)[2,])',
    'print(effect(lm(outcome ~ primary, d)))',
    'for (i in 3:ncol(d)) print(effect(lm(outcome ~ ., d[-i])))',
    'print(effect(lm(outcome ~ ., d[-which.max(cook),,drop=FALSE])))',
    'plot(fit, which=c(1,2,4))',
    '',
  ].join('\n')
}

// Recalculate both fits from the original file. No column or level text enters R code.
export function inquiryScript(plan: InquiryPlan, figure: ExploreFigure) {
  const group = figure.method === 'groups'
  const check = figure.investigation!
  return [
    ...readScript([index(plan.outcome) + 1, index(plan.predictor) + 1]),
    'options(digits=15)',
    'fence <- function(v) {',
    '  q <- quantile(v,c(.25,.75),type=7)',
    '  v < q[1]-1.5*diff(q) | v > q[2]+1.5*diff(q)',
    '}',
    'y <- as.numeric(d[[1]][ok])',
    group
      ? `x <- factor(d[[2]][ok], levels=sort(unique(d[[2]][ok]),method="radix"))
fit <- function(y,x) {
  a <- split(y,x)
  print(sapply(a,function(v) c(n=length(v),mean=mean(v),sd=sd(v))))
  tests <- combn(names(a),2,function(pair) {
    l <- a[[pair[1]]]
    r <- a[[pair[2]]]
    t <- t.test(l,r,var.equal=FALSE)
    data.frame(left=pair[1],right=pair[2],difference=mean(l)-mean(r),
               low=t$conf.int[1],high=t$conf.int[2],p=t$p.value)
  }, simplify=FALSE)
  contrasts <- do.call(rbind,tests)
  print(transform(contrasts,holm=p.adjust(p,"holm")))
}
omit <- as.logical(ave(y,x,FUN=fence))
score <- abs(y-ave(y,x,FUN=mean))/(ave(y,x,FUN=length)-1)`
      : `x <- as.numeric(d[[2]][ok])
fit <- function(y,x) {
  z <- x-mean(x)
  line <- lm(y~z)
  curve <- lm(y~z+I(z^2))
  rmse <- function(m) sqrt(mean((residuals(m)/(1-hatvalues(m)))^2))
  slope <- unname(coef(line)[2])
  se <- sqrt(sum((z * residuals(line) / (1-hatvalues(line)))^2))/sum(z^2)
  margin <- qt(.975,df.residual(line))*se
  print(c(slope=slope,low=slope-margin,high=slope+margin))
  print(c(line=rmse(line),quadratic=rmse(curve)))
}
omit <- fence(x) | fence(y)
z <- x-mean(x)
score <- cooks.distance(lm(y~z+I(z^2)))`,
    'cat("Primary analysis\\n")',
    'fit(y,x)',
    'if (!any(omit)) omit[which(score >= max(score)*(1-1e-12))[1]] <- TRUE',
    'stopifnot(sum(omit) == ' + check.omitted + ')',
    check.refit
      ? 'cat("Sensitivity refit\\n")\nfit(y[!omit],x[!omit])'
      : 'cat("Sensitivity fit withheld. See study report.\\n")',
    '',
  ].join('\n')
}

export function regressionScript(plan: RegressionPlan, strategies?: Strategies) {
  if(plan.strategies && !strategies) throw Error('Missing the saved model comparison.')
  const script = trainingScript(plan)
  if (!plan.external) return script
  // Capture the original labels before either complete-case filtering or recoding.
  return (
    script
      .replace(
        '# Rscript study.R original.csv   (or original.tsv)',
        (plan.transport
          ? '# Rscript study.R training.csv calibration.csv test.csv'
          : '# Rscript study.R training.csv validation.csv') +
          '   (or .tsv)\n# Verify all file fingerprints, compatible measurements and disjoint subjects first.',
      )
      .replace('ok <- complete.cases(d)', 'rawTrain <- d\nok <- complete.cases(d)') +
    `# External validation. Score fixed training fits without tuning.
options(digits=12)
binary <- ${plan.event !== undefined ? 'TRUE' : 'FALSE'}
readCohort <- function(path,sites=FALSE) {
z <- read.table(path,header=TRUE,sep=if(endsWith(tolower(path),".tsv")) "\\t" else ",",
                quote='"',comment.char="",colClasses="character",na.strings=NULL,
                check.names=FALSE,fileEncoding="UTF-8-BOM")
names(z) <- trimws(names(z))
stopifnot(!anyDuplicated(names(z)))
${plan.site ? `if(sites){
site <- trimws(z[[${Number(plan.site.slice(1))}]])
stopifnot(!any(toupper(site) %in% c("", "NA", "N/A", "NULL")),length(unique(site)) %in% 2:12)
}` : ''}
z <- z[names(rawTrain)]
for (j in seq_along(z)) {
  v <- trimws(z[[j]])
  v[toupper(v) %in% c("", "NA", "N/A", "NULL")] <- NA_character_
  labs <- unique(na.omit(rawTrain[[j]]))
  if (length(labs)==2) {
    stopifnot(all(is.na(v) | v %in% labs))
    z[[j]] <- as.numeric(v==labs[if (j==1) ${plan.event === 0 ? 1 : 2} else 2])
  } else {
    z[[j]] <- as.numeric(v)
    stopifnot(all(is.na(v) | is.finite(z[[j]])))
  }
}
names(z) <- names(d)
keep <- complete.cases(z)
${strategies?'extra <- z[!keep & !is.na(z$outcome),,drop=FALSE]\n':''}z <- z[keep,,drop=FALSE]
${strategies?'attr(z,"extra") <- extra':''}
${plan.site ? 'if(sites) attr(z,"siteMap") <- list(all=site,used=site[keep])' : ''}
stopifnot(nrow(z)>=20,!binary || min(sum(z$outcome),sum(1-z$outcome))>=5)
z
}
z <- readCohort(commandArgs(trailingOnly=TRUE)[2]${plan.site && !plan.transport ? ",TRUE":""})
outside <- rep(FALSE,nrow(z))
for (j in 2:ncol(z)) {
  x <- d[[j]]
  v <- z[[j]]
  beyond <- v<min(x) | v>max(x)
  outside <- outside | beyond
  print(c(train=mean(x),validation=mean(v),shift=(mean(v)-mean(x))/sd(x),outside=sum(beyond)))
}
score <- function(e) if (binary) mean(e) else sqrt(mean(e))
predictFrom <- function(train,test) {
  model <- if(binary) glm(outcome~.,train,family=binomial(),control=glm.control(epsilon=1e-14)) else lm(outcome~.,train)
  stopifnot(!anyNA(coef(model)), !binary || model$converged)
  predict(model,newdata=test,type="response")
}
errors <- function(pred) (z$outcome-pred)^2
constant <- errors(mean(d$outcome))
predicted <- predictFrom(d,z)
base <- errors(predicted)
reference <- constant
omitted <- numeric()
${
  plan.refine
    ? `if (!is.null(joint)) {
  reference <- base
  means <- colMeans(d)
  extend <- function(a) {
    for(j in active) a[[paste0("extra",j)]] <- (a$primary-means[2])*(a[[j+2]]-means[j+2])
    a
  }
  train <- extend(d)
  held <- extend(z)
  predicted <- predictFrom(train,held)
  omitted <- vapply(paste0("extra",active),function(key)
    score(errors(predictFrom(train[names(train)!=key],held))),numeric(1))
}`
    : ''
}
loss <- errors(predicted)
delta <- reference-loss
cat("External scores",score(constant),score(base),score(loss),omitted,intToUtf8(10))
print(c(observed=mean(z$outcome),predicted=mean(predicted),outside=sum(outside),
        offsetShare=if(mean(loss)>0) mean(predicted-z$outcome)^2/mean(loss) else 0,
        gain=mean(delta),margin=1.96*sd(delta)/sqrt(nrow(z))))
if (min(sum(outside),sum(!outside))>=10) print(c(inside=score(loss[!outside]),outside=score(loss[outside])))
` +
    (plan.transport ? transportScript(!!plan.site, strategies) : '') +
    (plan.site ? siteScript : '') +
    (plan.transport && plan.site ? pairedSiteScript : '') +
    (strategies && plan.site ? alternativeSiteScript : '')
  )
}

// Select the correction before reading the third file.
const transportScript = (sites:boolean, strategies?:Strategies) => `
link <- function(p) if(binary) qlogis(pmin(1-1e-12,pmax(1e-12,p))) else p
corrected <- function(co,x) {
  eta <- co[1]+co[2]*x
  if(binary) plogis(eta) else eta
}
shift <- function(x,y) {
  a <- if(binary) uniroot(function(a) sum(plogis(x+a))-sum(y),c(-60,60),tol=1e-13)$root else mean(y-x)
  c(a,1)
}
rescale <- function(x,y) {
  if(length(y)<30 || sd(x)==0 || (binary && min(sum(y),sum(1-y))<10)) return(NULL)
  if(binary) {
    m <- tryCatch(glm(y~x,family=binomial(),control=glm.control(epsilon=1e-14,maxit=50)),error=function(e) NULL)
    if(is.null(m) || !m$converged || m$boundary || anyNA(coef(m)) ||
       min(fitted(m)*(1-fitted(m)))<1e-14 || max(hatvalues(m))>=1-1e-9 ||
       max(abs(confint.default(m)[2,]))>log(1e100)) return(NULL)
  } else m <- lm(y~x)
  b <- unname(coef(m)[2])
  if(!is.finite(b) || b<=0 || (binary && max(abs(b*x))>40)) return(NULL)
  c(shift(b*x,y)[1],b)
}
foldsFor <- function(n) {
  seed <- 1701
  order <- seq_len(n)
  for(i in length(order):2) {
    seed <- (seed*16807) %% 2147483647
    j <- 1 + seed %% i
    order[c(i,j)] <- order[c(j,i)]
  }
  fold <- integer(n)
  fold[order] <- (seq_len(n)-1) %% 5
  fold
}
trainingReference <- function(d) {
  stopifnot(nrow(d)>=20)
  fold <- foldsFor(nrow(d))
  loss <- numeric(nrow(d))
  for(k in 0:4) {
    a <- d[fold!=k,]
    b <- d[fold==k,]
    if(length(omitted)>0) {
      loss[fold==k] <- jointFit(a,b)["joint"]
    } else {
      stopifnot(nrow(a)>=5*ncol(a),!binary || min(sum(a$outcome),sum(1-a$outcome))>=5*(ncol(a)-1))
      loss[fold==k] <- (b$outcome-predictFrom(a,b))^2
    }
  }
  score(loss)
}
cat("Training reference",tryCatch(trainingReference(d),error=function(e) NA_real_),intToUtf8(10))
chooseCorrection <- function(x,y) {
  fallback <- shift(x,y)
  other <- rescale(x,y)
  if(is.null(other)) return(fallback)
  fold <- foldsFor(length(y))
  a <- b <- numeric(5)
  for(k in 0:4) {
    keep <- fold!=k
    alt <- rescale(x[keep],y[keep])
    if(is.null(alt)) return(fallback)
    error <- function(co) sum((y[!keep]-corrected(co,x[!keep]))^2)
    a[k+1] <- error(shift(x[keep],y[keep]))
    b[k+1] <- error(alt)
  }
  wins <- sum(b<a*(1-1e-10))
  print(c(offset=sum(a)/length(y),scaled=sum(b)/length(y),wins=wins))
  if(wins>=4 && sum(b)<sum(a)*(1-1e-10)) other else fallback
}
co <- chooseCorrection(link(predicted),z$outcome)
cat("Frozen correction",co,intToUtf8(10))
${strategies?freezeAlternatives(strategies):''}
${strategies?.ridge?freezePredictive:''}
${strategies?.selection?chooseFill:''}
test <- readCohort(commandArgs(trailingOnly=TRUE)[3]${sites?',TRUE':''})
original <- if(length(omitted)>0) predictFrom(train,extend(test)) else predictFrom(d,test)
updated <- corrected(co,link(original))
before <- (test$outcome-original)^2
after <- (test$outcome-updated)^2
delta <- before-after
cat("Third cohort",score(before),score(after),mean(updated),mean(delta),
    1.96*sd(delta)/sqrt(nrow(test)),intToUtf8(10))
outside <- rep(FALSE,nrow(test))
for(j in 2:ncol(test)) {
  x <- d[[j]]
  v <- test[[j]]
  beyond <- v<min(x) | v>max(x)
  outside <- outside | beyond
  print(c(train=mean(x),calibration=mean(z[[j]]),test=mean(v),shift=(mean(v)-mean(x))/sd(x),outside=sum(beyond)))
}
if(min(sum(outside),sum(!outside))>=10)
  print(rbind(original=c(score(before[!outside]),score(before[outside])),
              corrected=c(score(after[!outside]),score(after[outside]))))
${strategies?testAlternatives:''}
${strategies?.ridge?testPredictive:''}
${strategies?.selection?testFill:''}
${sites?`z <- test
predicted <- original
loss <- before
constant <- (z$outcome-mean(d$outcome))^2`:''}
`


const siteScript = `
siteMap <- attr(z,"siteMap")
keys <- unique(siteMap$all)
summaries <- do.call(rbind,lapply(seq_along(keys),function(i){
  k <- siteMap$used==keys[i]
  n <- sum(k)
  total <- sum(siteMap$all==keys[i])
  if(n<20 || (binary && min(sum(z$outcome[k]),sum(1-z$outcome[k]))<5))
    return(c(i,n,total,rep(NA_real_,7)))
  c(i,n,total,score(loss[k]),score(constant[k]),mean(z$outcome[k]),mean(predicted[k]),
    sum(outside[k]),mean(loss[k]),sd(loss[k])/sqrt(n))
}))
colnames(summaries) <- c("site","n","total","model","baseline","observed","predicted","outside","mse","se")
eligible <- which(!is.na(summaries[,"model"]))
stopifnot(length(eligible)>=2)
print(summaries)
for(i in eligible){
  rest <- summaries[setdiff(eligible,i),,drop=FALSE]
  w <- rest[,"n"]/sum(rest[,"n"])
  gap <- summaries[i,"mse"]-sum(w*rest[,"mse"])
  margin <- 3*sqrt(summaries[i,"se"]^2+sum((w*rest[,"se"])^2))
  cat("Site comparison",i,summaries[i,"model"],gap,margin,intToUtf8(10))
}
`

const pairedSiteScript = `
for(i in eligible){
  k <- siteMap$used==keys[i]
  gain <- mean(delta[k])
  biasGain <- mean(original[k]-test$outcome[k])^2-mean(updated[k]-test$outcome[k])^2
  cat("Site update",i,score(after[k]),mean(updated[k]),gain,
      3*sd(delta[k])/sqrt(sum(k)),biasGain,gain-biasGain,intToUtf8(10))
}
`

// Refit the eligible designs from the saved plan. Only fixed model names enter R.
function freezeAlternatives(s:Strategies) {
  const models=['primary','additive','quadratic','interaction']
    .filter(k=>s.candidates.some(c=>c.model===k)).map(k=>'"'+k+'"')
  return `
# Same eligible specifications as the browser after training support and stability checks.
designs <- c(${models.join(',')})
design <- function(a,k) {
  if(k=="primary") return(a[1:2])
  if(k=="quadratic") a$extra <- (a$primary-mean(d$primary))^2
  if(k=="interaction") a$extra <- (a$primary-mean(d$primary))*(a$cov1-mean(d$cov1))
  a
}
alternative <- function(a,k) predictFrom(design(d,k),design(a,k))
best <- Inf
choice <- NULL
for(k in designs) {
  metric <- score((z$outcome-alternative(z,k))^2)
  cat("Calibration candidate",k,metric,intToUtf8(10))
  if(metric<best*(1-1e-10)) {
    best <- metric
    choice <- k
  }
}
twoLevel <- vapply(rawTrain,function(v) length(unique(na.omit(v)))==2,logical(1))
shiftSize <- sapply(2:ncol(d),function(j) abs(mean(z[[j]])-mean(d[[j]]))/sd(d[[j]]))
splitCol <- 1+which.max(shiftSize)
boundary <- if(twoLevel[splitCol]) 0.5 else median(d[[splitCol]])
imputedLoss <- function(extra,center) {
    a <- extra
    for(j in 2:ncol(a)){
      v <- d[[j]]
      a[[j]][is.na(a[[j]])] <- if(twoLevel[j]) as.numeric(mean(v)>0.5) else center(v)
    }
    (a$outcome-predictFrom(d,a))^2
  }
supported <- function(y) length(y)>=20 && (!binary || min(sum(y),sum(1-y))>=5)
groups <- function(a,e) {
  high <- a[[splitCol]]>boundary
  if(supported(a$outcome[high]) && supported(a$outcome[!high]))
    c(mean(high),mean(e[!high]),mean(e[high]))
}
origin <- groups(z,loss)
`
}

const testAlternatives=`
pairedGain <- function(x) c(mean(x),1.96*sd(x)/sqrt(length(x)))
if(!is.null(choice)) {
  errorsAlt <- (test$outcome-alternative(test,choice))^2
  cat("Test alternative",choice,score(errorsAlt),pairedGain(before-errorsAlt),intToUtf8(10))
}
destination <- groups(test,before)
if(!is.null(origin) && !is.null(destination)) {
  mix <- (destination[1]-origin[1])*(destination[3]-destination[2])
  cat("Population MSE",mix,mean(before)-mean(loss)-mix,intToUtf8(10))
}
extra <- attr(test,"extra")
cat("Additional rows",nrow(extra),intToUtf8(10))
if(supported(extra$outcome)){
  med <- imputedLoss(extra,median)
  avg <- imputedLoss(extra,mean)
  cat("Missing predictors",score(med),score(avg),score((extra$outcome-mean(d$outcome))^2),
      pairedGain(avg-med),intToUtf8(10))
}
`

const alternativeSiteScript = `
if(!is.null(choice)) for(i in eligible){
  k <- siteMap$used==keys[i]
  cat("Site alternative",i,score(errorsAlt[k]),sd(before[k]-errorsAlt[k])/sqrt(sum(k)),intToUtf8(10))
}
`

const freezePredictive = `
# Fit standardized ridge models using only complete training observations.
trainX <- as.matrix(d[-1])
centers <- colMeans(trainX)
scales <- sqrt(colMeans(scale(trainX,centers,FALSE)^2))
designMatrix <- function(x) cbind(1,scale(as.matrix(x[-1]),centers,scales))
X <- designMatrix(d)
ridgeFit <- function(lambda) {
  penalty <- diag(c(0,rep(nrow(X)*lambda,ncol(X)-1)))
  y <- d$outcome
  if(!binary) return(solve(crossprod(X)+penalty,crossprod(X,y)))
  objective <- function(b) {
    eta <- drop(X%*%b)
    sum(pmax(eta,0)-y*eta+log1p(exp(-abs(eta))))+sum(b*(penalty%*%b))/2
  }
  gradient <- function(b) drop(crossprod(X,plogis(X%*%b)-y)+penalty%*%b)
  fit <- optim(rep(0,ncol(X)),objective,gradient,method="BFGS",
               control=list(maxit=500,reltol=1e-14))
  stopifnot(fit$convergence==0,max(abs(gradient(fit$par)))/nrow(X)<1e-6)
  fit$par
}
ridgeLoss <- function(x,b) {
  eta <- drop(designMatrix(x)%*%b)
  (x$outcome-(if(binary) plogis(eta) else eta))^2
}
grid <- c(.001,.01,.1,1,10)
fits <- lapply(grid,ridgeFit)
ridgeScores <- vapply(fits,function(b) score(ridgeLoss(z,b)),numeric(1))
selected <- 1
for(i in seq_along(grid)) if(ridgeScores[i]<ridgeScores[selected]*(1-1e-10)) selected <- i
cat("Ridge calibration",ridgeScores,intToUtf8(10))
drawLoss <- function(extra) {
  x <- as.matrix(extra[-1])
  cutoffs <- ifelse(twoLevel[-1],0.5,apply(trainX,2,median))
  strataKey <- apply(sweep(x,2,cutoffs,">"),1,function(v) paste(ifelse(is.na(v),"*",as.integer(v)),collapse=""))
  strataIndex <- match(strataKey,unique(strataKey))
  pools <- lapply(which(!duplicated(strataKey)),function(i) {
    ok <- rep(TRUE,nrow(trainX))
    for(j in which(!is.na(x[i,]))) ok <- ok & ((x[i,j]>cutoffs[j])==(trainX[,j]>cutoffs[j]))
    which(ok)
  })
  if(min(lengths(pools))>=5) {
    state <- 1701
    pooled <- numeric(nrow(x))
    for(draw in 1:20) {
      u <- numeric(nrow(trainX)+nrow(x))
      for(i in seq_along(u)) {
        state <- (state*16807)%%2147483647
        u[i] <- state/2147483647
      }
      weights <- -log(head(u,nrow(trainX)))
      sums <- lapply(pools,function(pool) cumsum(weights[pool]))
      completed <- x
      for(i in seq_len(nrow(x))) {
        k <- strataIndex[i]
        cdf <- sums[[k]]
        donor <- pools[[k]][which(cdf>=u[nrow(trainX)+i]*tail(cdf,1))[1]]
        missing <- is.na(x[i,])
        completed[i,missing] <- trainX[donor,missing]
      }
      a <- extra
      a[-1] <- as.data.frame(completed)
      pooled <- pooled+predictFrom(d,a)/20
    }
    return((extra$outcome-pooled)^2)
  }
  NULL
}
`

const chooseFill = `
# Select only on incomplete calibration cases with known outcomes.
incomplete <- attr(z,"extra")
frozen <- NULL
if(supported(incomplete$outcome)) {
  candidates <- c(mean=score(imputedLoss(incomplete,mean)),median=score(imputedLoss(incomplete,median)))
  multiple <- drawLoss(incomplete)
  if(!is.null(multiple)) candidates <- c(candidates,multiple=score(multiple))
  frozen <- "mean"
  for(method in names(candidates)) if(candidates[method]<candidates[frozen]*(1-1e-10)) frozen <- method
  cat("Frozen fill",frozen,nrow(incomplete),candidates,intToUtf8(10))
} else cat("No calibration selection",nrow(incomplete),intToUtf8(10))
`

const testFill = `
if(!is.null(frozen) && supported(extra$outcome)) {
  err <- switch(frozen,mean=avg,median=med,multiple=miErrors)
  if(!is.null(err)) cat("Selected fill test",score(err),pairedGain((extra$outcome-mean(d$outcome))^2-err),intToUtf8(10))
  else cat("Selected fill unavailable",intToUtf8(10))
}
`

const testPredictive = `
ridgeErrors <- ridgeLoss(test,fits[[selected]])
cat("Ridge test",grid[selected],score(ridgeErrors),pairedGain(before-ridgeErrors),intToUtf8(10))
# Multiple imputation for prediction only, averaging responses from the fixed additive fit.
if(supported(extra$outcome)) {
  miErrors <- drawLoss(extra)
  if(!is.null(miErrors)){
    cat("Multiple imputation",score(miErrors),pairedGain(avg-miErrors),intToUtf8(10))
  } else cat("Donor support insufficient",intToUtf8(10))
}
`

const pooledScript = `
# Reproduce the pooled slope estimates and 95% intervals in original file order.
options(digits=15)
d <- as.matrix(d[!is.na(d$outcome),,drop=FALSE])
missing <- colSums(is.na(d))
ord <- order(missing,seq_along(missing))
complete <- complete.cases(d)
stopifnot(sum(complete)>=max(20,5*ncol(d)),any(!complete))
if(binary) stopifnot(min(table(d[complete,1]))>=5*(ncol(d)-1))
cat("Complete, analyzed",sum(complete),nrow(d),intToUtf8(10))
# Draw standard normals in exactly the same order as the browser.
state <- 2417
uniform <- function(n) {
  u <- numeric(n)
  for(i in seq_along(u)){
    state <<- (state*16807)%%2147483647
    u[i] <- state/2147483647
  }
  u
}
normal <- function(n) {
  u <- uniform(2*n)
  sqrt(-2*log(u[seq(1,2*n,2)]))*cos(2*pi*u[seq(2,2*n,2)])
}
fit <- function(x) {
  dat <- as.data.frame(x)
  m <- if(binary) glm(outcome~.,data=dat,family=binomial(),control=glm.control(epsilon=1e-14,maxit=50)) else lm(outcome~.,data=dat)
  stopifnot(!anyNA(coef(m)),!binary || m$converged)
  cbind(coef(m)[-1],diag(vcov(m))[-1])
}
display <- function(x) if(binary) exp(x) else x
print(display(fit(d[complete,,drop=FALSE])[,1]))
M <- 20
fits <- replicate(M,{
  x <- d
  for(i in which(missing[ord]>0)) {
    j <- ord[i]
    ok <- !is.na(d[,j])
    prev <- ord[seq_len(i-1)]
    stopifnot(!anyNA(d[ok,prev]),length(unique(d[ok,j]))>2)
    X <- cbind(1,x[,prev,drop=FALSE])
    A <- X[ok,,drop=FALSE]
    model <- lm.fit(A,x[ok,j])
    stopifnot(model$rank==ncol(A))
    sigma <- sqrt(sum(model$residuals^2)/sum(normal(model$df.residual)^2))
    beta <- model$coefficients+sigma*qr.solve(A,normal(sum(ok)))
    donor <- drop(A%*%model$coefficients)
    tie <- uniform(sum(ok))
    target <- drop(X[!ok,,drop=FALSE]%*%beta)
    picks <- floor(uniform(length(target))*5)+1
    x[!ok,j] <- vapply(seq_along(target),function(k) {
      closest <- order(abs(donor-target[k]),donor,ifelse(donor<target[k],-tie,tie))[1:5]
      sorted <- closest[order(donor[closest],tie[closest])]
      x[ok,j][sorted[picks[k]]]
    },numeric(1))
  }
  fit(x)
},simplify=FALSE)
dfcom <- nrow(d)-ncol(d)
for(j in seq_len(ncol(d)-1)) {
  q <- vapply(fits,function(f) f[j,1],numeric(1))
  U <- mean(vapply(fits,function(f) f[j,2],numeric(1)))
  B <- var(q)
  Tvar <- U+(1+1/M)*B
  lambda <- (1+1/M)*B/Tvar
  dfobserved <- (1-lambda)*dfcom*(dfcom+1)/(dfcom+3)
  df <- 1/(1/dfobserved+lambda^2/(M-1))
  bounds <- mean(q)+c(-1,1)*qt(.975,df)*sqrt(Tvar)
  # estimate, lower and upper bounds, within and between variance, degrees of freedom
  cat("Pooled",j,display(mean(q)),display(bounds),U,B,df,intToUtf8(10))
}
`
