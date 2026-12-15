# Run from the repository root with Rscript --vanilla benchmarks/cohort.R.
# Only base/recommended R and the same Node runtime as the UI tests are required.
options(digits = 16, warn = 2)
args <- commandArgs(trailingOnly = TRUE)
if (length(args) && !identical(args, "--example")) stop("Only --example is supported.")

# Pivot selected scheduled measurements. Reject ambiguous duplicates rather
# than aggregating repeated observations into a single apparent visit.
wide <- function(id, time, value, schedule, prefix) {
  stopifnot(!anyDuplicated(data.frame(id, time)))
  ids <- unique(as.character(id))
  result <- data.frame(ID = ids)
  for (t in schedule) {
    rows <- time == t
    result[[paste0(prefix, t)]] <- value[rows][match(ids, as.character(id[rows]))]
  }
  result
}

check <- function(name, data, visits, numeric_fields = character(), group = NULL) {
  csv <- capture.output(write.csv(data, row.names = FALSE, na = "NA"))
  output <- system2("node", c("--experimental-strip-types", "frontend/bench/cohort.mjs"),
                    stdout = TRUE, input = csv)
  stopifnot(is.null(attr(output, "status")), length(output) > 2)
  totals <- scan(text = output[1], sep = ",", quiet = TRUE)
  result <- read.csv(text = paste(output[-1], collapse = "\n"), na.strings = "",
                     colClasses = "character")
  number <- function(actual, expected, field) {
    actual <- as.numeric(actual)
    expected <- as.numeric(expected)
    if (!identical(is.na(actual), is.na(expected)) ||
        any(!is.finite(actual[!is.na(actual)])) ||
        any(abs(actual - expected) > 1e-10, na.rm = TRUE)) {
      stop(name, " / ", field, " expected ", toString(expected), " got ", toString(actual))
    }
  }
  stopifnot(nrow(result) > 0, all(result$missing_rule == "common"),
            all(result$section %in% c("baseline", "visit", "pattern")))
  v <- subset(result, section == "visit")
  p <- subset(result, section == "pattern")
  b <- subset(result, section == "baseline")
  n <- nrow(data)
  seen <- !is.na(data[visits])
  recorded <- rowSums(seen)
  # A later observation after a gap makes the number of observations
  # smaller than the index of the last observed visit.
  last <- apply(seen, 1, function(x) max(c(0, which(x))))
  expected <- c(
    sum(recorded == length(visits)),
    sum(recorded > 0 & recorded == last & last < length(visits)),
    sum(recorded < last),
    sum(recorded == 0),
    sum(seen),
    length(seen)
  )
  number(totals, expected, "chart totals")
  stopifnot(identical(v$field, visits))
  number(v$total, rep(n, length(visits)), "visit denominators")
  number(v$observed, colSums(seen), "observations")
  number(v$missing, colSums(!seen), "missing")
  number(v$percent, 100 * colMeans(!seen), "missing percent")
  number(v$recorded_after_previous_gap,
         c(NA, colSums(!seen[, -ncol(seen)] & seen[, -1])), "return counts")

  patterns <- table(apply(seen, 1, function(x) paste(ifelse(x, "R", "M"), collapse = "")))
  stopifnot(!anyDuplicated(p$level), setequal(names(patterns), p$level))
  number(p$count, patterns[p$level], "pattern counts")
  number(p$percent, 100 * patterns[p$level] / n, "pattern percent")
  number(p$total, rep(n, length(patterns)), "pattern denominators")

  if (!is.null(group)) {
    stopifnot(nlevels(group) == 2, !anyNA(group))
    if ("Arm" %in% names(data)) {
      stopifnot(all(result$split == "levels"), all(result$group_by == "Arm"))
    } else {
      stopifnot(all(result$split == "availability"), all(result$group_by == "Day21"))
    }
    check_row <- function(field, level = NULL) {
      category <- !is.null(level)
      row <- b[b$field == field & (if (category) b$level == level else is.na(b$level)), ]
      key <- paste(c(field, level), collapse = " / ")
      stopifnot(identical(row$group, levels(group)))
      values <- split(data[[field]], group)
      sizes <- lengths(values)
      samples <- lapply(values, function(x) x[!is.na(x)])
      observed <- lengths(samples)
      number(row$total, sizes, paste(key, "denominator"))
      number(row$observed, observed, paste(key, "observed"))
      number(row$missing, sizes - observed, paste(key, "missing"))
      if (category) {
        counts <- vapply(samples, function(x) sum(x == level), integer(1))
        estimates <- counts / observed
        variances <- estimates * (1 - estimates)
        number(row$count, counts, key)
        number(row$percent, 100 * estimates, paste(key, "percent"))
      } else {
        estimates <- vapply(samples, mean, numeric(1))
        variances <- vapply(samples, var, numeric(1))
        number(row$mean, estimates, paste(key, "mean"))
        number(row$sample_sd, sqrt(variances), paste(key, "SD"))
      }
      pooled <- sqrt(mean(variances))
      delta <- if (is.finite(pooled) && pooled > 0) diff(estimates) / pooled else NA_real_
      number(row$smd_second_minus_first, c(NA, delta), paste(key, "SMD"))
    }
    diets <- unique(na.omit(data$Diet))
    stopifnot(nrow(b) == 2 * (length(numeric_fields) + length(diets)))
    for (field in numeric_fields) check_row(field)
    for (diet in diets) check_row("Diet", diet)
  } else {
    stopifnot(!nrow(b))
  }
  cat(sprintf("%s passed. %d subjects, %d/%d measurements, %d baseline rows, %d patterns.\n",
              name, n, sum(seen), length(seen), nrow(b) / 2, length(patterns)))
}

# Keep only scheduled follow-ups that fit the eight-visit preview.
d <- datasets::ChickWeight
chicks <- wide(d$Chick, d$Time, d$weight, c(2, 4, 8, 12, 14, 16, 20, 21), "Day")
days <- names(chicks)[-1]
birth <- d[d$Time == 0, ]
idx <- match(chicks$ID, as.character(birth$Chick))
chicks$BaselineWeight <- birth$weight[idx]
chicks$Diet <- as.character(birth$Diet[idx])
available <- factor(ifelse(chicks$ID %in% as.character(d$Chick[d$Time == 21]),
                           "Recorded", "Missing"), levels = c("Recorded", "Missing"))
stopifnot(identical(as.integer(table(available)), c(45L, 5L)))
if (length(args)) {
  write.csv(chicks, row.names = FALSE, na = "NA")
  quit(save = "no")
}
cat(R.version.string, "\n")
check("ChickWeight", chicks, days, "BaselineWeight", available)

# Deliberate stress test. The artificial labels, constants and gaps are not study findings.
masked <- chicks
masked$Arm <- rep(c("B", "A"), nrow(masked) / 2)
masked$BaselineConstant <- 7
masked$BaselineSparse <- ifelse(seq_len(nrow(masked)) == 1, 0, NA_real_)
masked$BaselineWeight[c(1, 2, 5)] <- NA
masked$Diet[c(2, 4)] <- NA
masked[1, days] <- NA
masked[2, c("Day2", "Day12")] <- NA
masked[3, "Day16"] <- NA
check("ChickWeight (modified)", masked, days, c("BaselineWeight", "BaselineConstant", "BaselineSparse"),
      factor(masked$Arm, levels = c("B", "A")))

drug <- datasets::Indometh
samples <- wide(drug$Subject, drug$time, drug$conc, c(0.25, 0.5, 1, 2, 3, 4, 6, 8), "Hour")
check("Indometh", samples, names(samples)[-1])
