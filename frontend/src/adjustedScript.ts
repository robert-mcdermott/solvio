import { repairScript, testScript, probeScript } from './repairScript.ts'
import { splineScript } from './splineScript.ts'
import type { AnalysisRecord } from './chatReplay.ts'
import { rTable } from './workflowScript.ts'

// Never interpolate field names, observations or free text into R.
export function adjustedScript(run?: AnalysisRecord, independentR = '') {
  if (run?.settings.kind !== 'adjustedCohorts') return
  const { first, second, binary, external, repair, transport } = run.settings.plan
  if (!run.files || run.files.length !== (transport ? 3 : 2)) return
  if (
    ![first, second].every(
      (keys) =>
        Array.isArray(keys) &&
        keys.length >= 3 &&
        keys.length <= 6 &&
        new Set(keys).size === keys.length &&
        keys.every((k) => typeof k === 'string' && /^c(?:[1-9]\d?|100)$/.test(k)),
    ) ||
    first.length !== second.length ||
    ![run.input, external, ...(transport ? [transport] : [])].every(
      (d) => typeof d === 'string' && /^[a-f0-9]{64}$/.test(d),
    ) ||
    run.files.some((f) => !['csv', 'tsv'].includes(f.format))
  )
    return
  const lock: string[] = []
  if (transport && typeof repair !== 'object') return
  if (typeof repair === 'object') {
    const index = ['line', 'blend', 'offset', 'scaled'].indexOf(repair.method)
    if (
      index < 0 ||
      !Number.isFinite(repair.intercept) ||
      !Number.isFinite(repair.slope) ||
      !(repair.slope > 0)
    )
      return
    lock.push(
      repairScript,
      '# Stop before opening the test file if the independent selection disagrees with chat.',
      'stopifnot(locked$method == c("line","blend","offset","scaled")[' + (index + 1) + '],',
      '  locked$stable == ' + (repair.stable ? 'TRUE' : 'FALSE') + ',',
      '  isTRUE(all.equal(c(locked$intercept,locked$slope),c(' +
        repair.intercept +
        ',' +
        repair.slope +
        '),tolerance=1e-6)))',
    )
  }
  const checks = run.settings.plan.checks
  const verification = checks?.map((set, i) => {
    const terms = set.map((r) => r[0])
    if (!terms.every((t) => Number.isInteger(t) && t >= 0 && t <= 6))
      throw Error('Unexpected model index.')
    return (
      'print(adjusted_check(pairsOnly(' +
      (i ? 'b' : 'a') +
      '),binary,c(' +
      terms.join(',') +
      '),' +
      (i ? 9767 : 2417) +
      '))'
    )
  })
  const select = (keys: string[]) =>
    'd[,c(' + keys.map((k) => Number(k.slice(1))).join(',') + '),drop=FALSE]'
  return [
    '# Rscript --vanilla study.R first-file second-file' + (transport ? ' third-file' : ''),
    ...rTable(run.input, run.files[0].format, 1),
    'a <- ' + select(first),
    ...rTable(external, run.files[1].format, 2),
    'b <- ' + select(second),
    'binary <- ' + (binary ? 'TRUE' : 'FALSE'),
    `stopifnot(identical(names(a), names(b)))
print(names(a)) # outcome, exposure, adjustments
original_names <- names(a)
levels_a <- vector("list",ncol(a))
names(a) <- names(b) <- paste0("v",seq_along(a))
two <- logical(ncol(a))
for (j in seq_along(a)) {
  lev <- unique(na.omit(a[[j]]))
  two[j] <- length(lev)==2
  if (two[j]) {
    if (j==1 && binary && tolower(lev[1]) %in% c("1","true","case","yes")) lev <- rev(lev)
    stopifnot(setequal(lev, na.omit(b[[j]])))
    levels_a[[j]] <- lev
    print(lev) # reference then indicator
    a[[j]] <- match(a[[j]],lev)-1
    b[[j]] <- match(b[[j]],lev)-1
  } else {
    a[[j]] <- as.numeric(a[[j]])
    b[[j]] <- as.numeric(b[[j]])
  }
}
display <- if (binary) exp else identity
fit <- function(d) {
  m <- if (binary) glm(v1~., d, family=binomial()) else lm(v1~., d)
  if (anyNA(coef(m)) || df.residual(m)<=0 || (binary && (!m$converged || m$boundary))) stop("Unstable fit")
  if (binary) {
    se <- sqrt(vcov(m)[2,2])
    crit <- qnorm(.975)
  } else {
    X <- model.matrix(m)
    w <- solve(crossprod(X), t(X))[2,]
    se <- sqrt(sum((w*residuals(m)/(1-hatvalues(m)))^2))
    crit <- qt(.975, df.residual(m))
  }
  beta <- unname(coef(m)[2])
  c(n=nrow(d),estimate=display(beta),lower=display(beta-crit*se),upper=display(beta+crit*se),
    beta=beta,se=se,influential=sum(cooks.distance(m)>4/nrow(d)))
}
compare <- function(x,y) {
  f <- rbind(A=fit(x), B=fit(y))
  print(f,digits=10)
  print(display(diff(f[,"beta"])+c(0,-1,1)*qnorm(.975)*sqrt(sum(f[,"se"]^2))))
}
full <- function(d) d[complete.cases(d),]
pairsOnly <- function(d) d[complete.cases(d[,1:2]),]
fill <- function(d) {
  d <- pairsOnly(d)
  for (j in 3:ncol(d)) {
    v <- na.omit(d[[j]])
    d[[j]][is.na(d[[j]])] <- if (two[j]) as.numeric(mean(v)>.5) else median(v)
  }
  d
}
x <- full(a)
y <- full(b)
print("Adjusted, then contrast with approximate 95% CI")
compare(x,y)
print("Standardized differences B - A")
print((colMeans(y)-colMeans(x))/sqrt((sapply(x,var)+sapply(y,var))/2))
for (d in list(a,b)) {
  print(colSums(is.na(pairsOnly(d))))
  print(cor(full(d))[,1:2])
}
# Inspect numerical warnings. Solvio may withhold unstable secondary fits.
print("Crude, available pairs")
try(compare(full(a[,1:2]),full(b[,1:2])))
print("Crude, complete rows")
try(compare(x[,1:2],y[,1:2]))
print("Single-fill sensitivity")
try(compare(fill(a),fill(b)))
for (j in 3:ncol(x)) {
  print(paste("Omit column",j))
  try(compare(x[,-j],y[,-j]))
}
lo <- max(min(x$v2),min(y$v2))
hi <- min(max(x$v2),max(y$v2))
if (!two[2] && lo<hi) {
  print("Common exposure range")
  try(compare(x[x$v2>=lo & x$v2<=hi,],y[y$v2>=lo & y$v2<=hi,]))
}
`,
    ...(typeof run.settings.plan.spline === 'object' ? [splineScript] : []),
    ...lock,
    ...(run.settings.plan.probes ? [probeScript] : []),
    ...(transport ? [...rTable(transport, run.files[2].format, 3), testScript] : []),
    ...(run.settings.plan.assessment
      ? ['checks_c <- probe(collect=third,pred=p); print(checks_c)']
      : []),
    ...(verification && independentR
      ? [
          independentR,
          '# 0 additive, 1 squared exposure, 2-5 interactions, 6 imputed. Each row gives term, n, estimate, lower and upper.',
          ...verification,
        ]
      : []),
  ].join('\n')
}
