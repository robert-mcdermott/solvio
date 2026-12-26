# Run Rscript --vanilla verify.R in the extracted folder.
# The model specification stays data. Only fixed formulas are evaluated.
options(warn = 2)
for (pkg in c("digest", "jsonlite")) {
  if (!requireNamespace(pkg, quietly = TRUE)) stop("Missing R package ", pkg)
}
spec <- jsonlite::fromJSON(paste(readLines("study.json", encoding = "UTF-8", warn = FALSE),
                                collapse = "\n"), simplifyVector = FALSE)
stopifnot(length(spec$releases) > 0)
plan <- spec$settings
family <- if (is.null(plan$family)) "linear" else plan$family
repeated <- identical(family, "repeated")
stopifnot(length(spec$version) == 1, spec$version == (if (repeated) 2 else 1))
if (repeated) {
  stopifnot(identical(plan$unit, "visit"), identical(plan$participant, plan$key),
            length(plan$visit) == 1, is.null(plan$window), !length(plan$bindings))
  if (!requireNamespace("sandwich", quietly = TRUE)) stop("Missing R package sandwich")
}
predictors <- unlist(plan$predictors)
fields <- c(plan$field, predictors, plan$event)
stopifnot(family %in% c("linear", "logistic", "cox", "repeated"), length(predictors) >= 1,
          !anyDuplicated(c(plan$key, fields)), (family == "cox") == !is.null(plan$event))
if (family == "cox" && !requireNamespace("survival", quietly = TRUE)) stop("Missing R package survival")

# No filenames or executable expressions from the manifest are used as paths or formulas.
read_input <- function(pin, index, side) {
  sep <- if (grepl("\\.tsv$", pin$name, ignore.case = TRUE)) "\t" else ","
  path <- sprintf("inputs/%d-%d.%s", index, side, if (sep == "\t") "tsv" else "csv")
  size <- file.size(path)
  if (is.na(size) || size < 1 || size > 16 * 1024^2) stop("Missing or invalid input ", path)
  raw <- readBin(path, "raw", n = size)
  if (!identical(digest::digest(raw, algo = "sha256", serialize = FALSE), pin$sha256))
    stop("SHA-256 mismatch for ", path)
  text <- rawToChar(raw)
  Encoding(text) <- "UTF-8"
  d <- read.table(text = sub("^\ufeff", "", text), sep = sep, header = TRUE, quote = '"',
                  comment.char = "", colClasses = "character", check.names = FALSE,
                  na.strings = character(), row.names = NULL, fill = FALSE)
  names(d) <- trimws(names(d))
  ids <- d[[plan$key]]
  stopifnot(!anyDuplicated(names(d)), !is.null(ids), repeated || !anyDuplicated(ids),
            !anyNA(ids), all(nzchar(ids)), all(ids == trimws(ids)))
  d
}

convert <- function(x, field) {
  lower <- tolower(trimws(x))
  x[lower %in% c("", ".", "na", "n/a", "nan", "null")] <- NA_character_
  if (field %in% unlist(plan$categorical)) {
    pair <- Filter(function(item) identical(item$field, field), spec$coding)
    stopifnot(length(pair) == 1)
    labels <- c(pair[[1]]$reference, pair[[1]]$comparison)
    stopifnot(length(labels) == 2, setequal(x[!is.na(x)], labels))
    return(match(x, labels) - 1)
  }
  if (identical(field, plan$event) || (family == "logistic" && identical(field, plan$field))) {
    x[lower %in% c("yes", "true")] <- "1"
    x[lower %in% c("no", "false")] <- "0"
    stopifnot(all(as.numeric(x[!is.na(x)]) %in% c(0, 1)))
  }
  as.numeric(x)
}

linked <- function(item, index) {
  stopifnot(length(item$sources) == 2)
  left <- read_input(item$sources[[1]], index, 1)
  right <- read_input(item$sources[[2]], index, 2)
  if (repeated) {
    panel <- item$repeated$panel
    tables <- list(left, right)
    rows <- vapply(tables, nrow, integer(1))
    people <- vapply(tables, function(t) length(unique(t[[plan$key]])), integer(1))
    many <- which(rows > people)
    stopifnot(length(many) == 1, identical(plan$key, panel$key), identical(plan$visit, panel$visit))
    check(c(rows, people, many - 1), unlist(c(panel$rows, panel$people, panel$many)), "input sizes")
    left <- tables[[many]]
    right <- tables[[3 - many]]
    stopifnot(!anyDuplicated(right[[plan$key]]), !plan$visit %in% names(right),
              plan$field %in% names(left), plan$visit %in% names(left))
    origins <- ifelse(fields %in% names(left), many - 1, 2 - many)
    check(origins, unlist(panel$origins), "column sources")
    check(origins, unlist(spec$original$repeated$panel$origins), "consistent column sources")
    clock <- left[[plan$visit]]
    stopifnot(!anyNA(clock), all(nzchar(clock)), all(clock == trimws(clock)))
    offset <- grepl("^(visit[ ._-]?)?(days?|weeks?|months?|years?)$", plan$visit, ignore.case = TRUE)
    if (offset) {
      stopifnot(all(grepl("^[+-]?[0-9]+([.][0-9]+)?$", clock)))
      clock <- as.numeric(clock)
      stopifnot(all(is.finite(clock)))
    }
    if (anyDuplicated(data.frame(person = left[[plan$key]], visit = clock)))
      stop("Duplicate participant visit")
  }
  right_row <- match(left[[plan$key]], right[[plan$key]])
  keep <- !is.na(right_row)
  columns <- lapply(fields, function(name) {
    stopifnot(xor(name %in% names(left), name %in% names(right)))
    v <- if (name %in% names(left)) left[[name]][keep] else right[[name]][right_row[keep]]
    convert(v, name)
  })
  d <- as.data.frame(setNames(columns, c("y", paste0("x", seq_along(predictors)),
                                        if (family == "cox") "event")))
  ok <- complete.cases(d)
  roster <- left[[plan$key]][keep]
  if (repeated) {
    n <- length(unique(roster))
    baseline <- if (offset) sum(clock[keep] == 0) else 0
    check(c(length(roster), n, n, baseline),
          c(panel$matched, panel$common, panel$participants, panel$baseline), "linked visits")
  }
  list(id = roster[ok], data = d[ok, , drop = FALSE], roster = roster, gaps = is.na(d),
       clock = if (repeated) clock[keep], complete = ok)
}

check <- function(got, want, what) {
  if (length(got) != length(want) || !all(is.finite(got)) || !all(is.finite(want)) ||
      any(abs(got - want) > 1e-8 + 1e-6 * abs(want))) stop("Reproduction mismatch for ", what)
}

fit <- function(d, expected, label, ids = NULL, interval = FALSE) {
  if (nrow(d) != expected$n || !identical(expected$term$label, predictors[[1]]))
    stop("Sample size or predictor mismatch for ", label)
  model <- switch(family,
    repeated = ,
    linear = lm(y ~ ., data = d),
    logistic = glm(y ~ ., data = d, family = binomial(), control = glm.control(epsilon = 1e-12)),
    cox = survival::coxph(survival::Surv(y, event) ~ ., data = d, ties = "breslow",
                          control = survival::coxph.control(timefix = FALSE, eps = 1e-11)))
  if (family == "logistic" && !model$converged) stop("Logistic model did not converge")
  beta <- coef(model)[["x1"]]
  if (repeated) {
    sizes <- tabulate(match(ids, unique(ids)))
    k <- length(sizes)
    audit <- expected$repeated
    stopifnot(length(ids) == nrow(d), k >= 12, sum(sizes >= 2) >= 5)
    check(c(k, sum(sizes == 1), max(sizes)),
          c(audit$participants, audit$singletons, audit$largest), "participant clusters")
    variance <- sandwich::vcovCL(model, cluster = ids, type = "HC1", cadjust = TRUE)
    se <- sqrt(variance["x1", "x1"])
    critical <- qt(0.975, k - 1)
    cat(sprintf("Verified %d visits from %d participants (%d singletons)\n", nrow(d), k, sum(sizes == 1)))
  } else {
    se <- sqrt(vcov(model)["x1", "x1"])
    critical <- if (family == "linear") qt(0.975, df.residual(model)) else qnorm(0.975)
  }
  values <- beta + c(0, -1, 1) * critical * se
  if (family %in% c("logistic", "cox")) values <- exp(values)
  term <- expected$term
  check(values, c(term$value, term$low, term$high), label)
  cat(sprintf("%s   n = %d   %.9g [%.9g, %.9g]\n", label, nrow(d), values[1], values[2], values[3]))
  if (interval) values else values[1]
}

# Check the recorded mapping against every common complete record, in ID order.
# Keep raw fits unchanged. Restrict per-unit comparisons to the matched sample.
verify_scale <- function(release, original, latest, common) {
  audit <- release$scaleCheck
  if (is.null(audit)) return()
  stopifnot(length(common) == audit$n, audit$n >= 12)
  x <- original$data[match(common, original$id), , drop = FALSE]
  y <- latest$data[match(common, latest$id), , drop = FALSE]
  names(x) <- names(y) <- fields
  eligible <- setdiff(c(if (family == "linear") plan$field, predictors), unlist(plan$categorical))
  factors <- setNames(rep(1, length(fields)), fields)
  mapped <- character()
  for (p in audit$patterns) {
    name <- p$field
    stopifnot(name %in% eligible, !name %in% mapped, is.finite(p$multiplier),
              p$multiplier != 0, is.finite(p$offset))
    a <- x[[name]]
    b <- y[[name]]
    tolerance <- diff(range(b)) * 1.01e-9
    if (length(unique(a)) < 5 || length(unique(b)) < 5 ||
        all(abs(b-a) <= tolerance) ||
        any(abs(b - (p$multiplier*a + p$offset)) > tolerance))
      stop("Measurement scale mismatch for ", name)
    factors[[name]] <- p$multiplier
    mapped <- c(mapped, name)
  }
  aligned <- audit$onOriginalScale
  if (!is.null(aligned)) {
    stopifnot(length(mapped) > 0)
    for (name in setdiff(fields, mapped)) stopifnot(all(x[[name]] == y[[name]]))
    pair <- if (!is.null(release$sharedDelta)) release$shared else list(spec$original, release)
    stopifnot(length(pair) == 2, all(vapply(pair, function(row) row$n == audit$n, logical(1))))
    numbers <- function(t) c(t$value, t$low, t$high)
    factor <- factors[[predictors[[1]]]] / factors[[plan$field]]
    raw <- numbers(pair[[2]]$term)
    adjusted <- if (family == "linear") raw*factor else exp(log(raw)*factor)
    if (factor < 0) adjusted <- adjusted[c(1,3,2)]
    check(adjusted, numbers(aligned), "original scale")
    check(adjusted, numbers(pair[[1]]$term), "paired original estimate")
  }
  if (length(mapped)) cat("Verified paired measurement scales for", release$label, "\n")
}

# Evaluate the alert boundaries on the independently refitted intervals.
# A decision disagreement is worth reviewing even inside numerical fit tolerance.
verify_rules <- function(a, b, expected, scale = FALSE) {
  null <- if (family %in% c("logistic", "cox")) 1 else 0
  includes <- function(term) term[2] <= null && null <= term[3]
  rules <- list()
  if (scale) rules <- c(rules, list("scale"))
  if ((a[1] < null && b[1] > null) || (a[1] > null && b[1] < null))
    rules <- c(rules, list("direction"))
  if (includes(a) != includes(b)) rules <- c(rules, list("interval"))
  if (!is.null(spec$threshold)) {
    stopifnot(is.numeric(spec$threshold), length(spec$threshold) == 1,
              is.finite(spec$threshold), spec$threshold > 0)
    if (abs(b[1] - a[1]) >= spec$threshold) rules <- c(rules, list("threshold"))
  }
  if (!identical(rules, expected))
    stop("Alert decision mismatch. Check the recorded rules and numerical boundaries.")
  length(rules) > 0
}

# Keep the original complete cases and vary only the numeric time variable.
verify_timing <- function(audit, original, latest, reference, release) {
  if (is.null(audit$rows)) return()
  times <- as.numeric(unlist(audit$targets))
  width <- as.numeric(audit$window)
  stopifnot(identical(audit$clock, plan$visit), identical(plan$visit, predictors[[1]]),
            length(times) >= 1, length(times) <= 32, all(is.finite(times)),
            length(width) == 1, is.finite(width), width > 0, all(diff(times) > 2 * width),
            length(audit$rows) == 2, length(audit$shifted) == 2)
  target_fit <- function(d, recorded, index) {
    stopifnot(is.numeric(d$clock), length(d$clock) == recorded$repeated$panel$rows[[recorded$repeated$panel$many[[1]]+1]])
    slot <- findInterval(d$clock, times - width)
    stopifnot(all(slot >= 1), all(d$clock <= times[slot] + width),
              !anyDuplicated(data.frame(person = d$roster, visit = slot)))
    targets <- times[slot]
    check(sum(targets != d$clock), audit$shifted[[index]], "visits away from target")
    check(d$data$x1, d$clock[d$complete], "recorded visit times")
    d$data$x1 <- targets[d$complete]
    expected <- audit$rows[[index]]
    expected$repeated <- recorded$repeated
    fit(d$data, expected, paste("Target times", index), d$id, interval = TRUE)
  }
  a <- target_fit(original, reference, 1)
  b <- target_fit(latest, release, 2)
  check(b[1] - a[1], audit$delta, "target-time shift")
  check((b[1] - a[1]) - release$delta, audit$contrast, "visit timing contrast")
  if (!is.null(release$alertReview)) {
    verify_rules(a, b, release$alertReview$scheduled)
    cat("Verified scheduled-time alert rules for", release$label, "\n")
  }
  cat("Verified visit timing sensitivity for", release$label, "\n")
}

original <- linked(spec$original, 0)
base <- fit(original$data, spec$original, "Reference", original$id, interval = TRUE)
if (!is.null(spec$alertChecks)) stopifnot(length(spec$alertChecks) == length(spec$releases))
for (i in seq_along(spec$releases)) {
  release <- spec$releases[[i]]
  if (!is.null(release$reuse)) {
    stopifnot(identical(release$reuse$sources, release$sources))
    same <- which(vapply(seq_along(release$sources), function(j)
      identical(release$sources[[j]], spec$original$sources[[j]]), logical(1)))
    stopifnot(length(same) > 0, length(same) < length(release$sources),
              identical(release$sources[same], release$reuse$originals))
    cat("Verified reused original versions for", release$label, "\n")
  }
  latest <- linked(release, i)
  value <- fit(latest$data, release, release$label, latest$id, interval = TRUE)
  check(value[1] - base[1], release$delta, "change from reference")
  review <- release$alertReview
  if (!is.null(spec$alertChecks)) stopifnot(identical(spec$alertChecks[[i]], !is.null(review)))
  if (!is.null(review)) {
    triggered <- verify_rules(base, value, review$recorded, length(release$scaleCheck$patterns) > 0)
    stopifnot(identical(triggered, release$alert), is.null(review$scheduled) == is.null(release$timing$rows))
    cat("Verified recorded alert rules for", release$label, "\n")
  }
  if (repeated) {
    stopifnot(is.null(release$sharedDelta), is.null(release$scaleCheck))
    verify_timing(release$timing, original, latest, spec$original, release)
    next
  }
  common <- intersect(original$id, latest$id)
  verify_scale(release, original, latest, common)
  roster <- intersect(original$roster, latest$roster)
  if (!is.null(release$rosterSize)) {
    stopifnot(length(roster) == release$rosterSize)
    recovered <- colSums(original$gaps[original$roster %in% latest$id, , drop = FALSE])
    lost <- colSums(latest$gaps[latest$roster %in% original$id, , drop = FALSE])
    stopifnot(length(release$gaps) == sum(recovered + lost > 0))
    for (gap in release$gaps) {
      j <- match(gap$field, fields)
      stopifnot(recovered[[j]] == gap$recovered, lost[[j]] == gap$lost)
    }
  }
  if (!is.null(release$common)) stopifnot(length(common) == release$common)
  if (!is.null(release$sharedDelta)) {
    stopifnot(length(release$shared) == 2)
    before <- fit(original$data[original$id %in% common, , drop = FALSE],
                  release$shared[[1]], "  Reference on shared participants")
    after <- fit(latest$data[latest$id %in% common, , drop = FALSE],
                 release$shared[[2]], "  Update on shared participants")
    check(after - before, release$sharedDelta, "shared-participant change")
    if (!is.null(release$availability$rows)) {
      stopifnot(length(release$availability$rows) == 2)
      a <- fit(original$data[original$id %in% roster, , drop = FALSE],
               release$availability$rows[[1]], "  Reference within linked roster")
      b <- fit(latest$data[latest$id %in% roster, , drop = FALSE],
               release$availability$rows[[2]], "  Update within linked roster")
      check(b - a, release$availability$delta, "linked roster shift")
      check((b - a) - (after - before), release$availability$contrast, "completeness contrast")
    }
  }
}
cat("Verified input hashes, sample sizes, first-term estimates, 95% intervals and recorded shifts.\n")
print(sessionInfo())
