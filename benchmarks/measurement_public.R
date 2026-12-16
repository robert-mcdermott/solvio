# Reference calculations from published tables, independent of Solvio's planner.
# Run in a clean R process. No rows are written to disk or sent to a provider.
cases <- list()
add <- function(id, question, table, challenge, expected = NULL, changes = NULL, outside = NULL) {
  csv <- paste(capture.output(write.csv(table, row.names = FALSE, na = "")), collapse = "\n")
  entry <- list(id = id, question = question, csv = csv, expected = expected, challenge = challenge)
  if (!is.null(changes)) {
    entry$pairs <- sum(!is.na(changes))
    entry$total <- length(changes)
    entry$mean <- mean(changes, na.rm = TRUE)
    entry$outside <- outside
  }
  cases[[length(cases) + 1L]] <<- entry
}

# Match records by subject, never by the order of observations.
d <- as.data.frame(nlme::Orthodont)
wide <- reshape(d[c("Subject", "age", "distance")], idvar = "Subject", timevar = "age",
                direction = "wide")
stopifnot(nrow(wide) == 27)
teeth <- data.frame(wide$distance.14, wide$Subject, wide$distance.8, wide$distance.12)
names(teeth) <- c("year 14 distance (mm)", "subject ID", "baseline distance (mm)", "year 12 distance (mm)")
add("orthodont", "Estimate paired change in distance from baseline to year 14.",
    teeth, c("paired","c2","c3","c4"), c("paired","c2","c3","c1"),
    wide$distance.14 - wide$distance.8)
add("orthodont-ambiguous", "Estimate paired change in distance from baseline to follow-up.",
    teeth, c("paired","c2","c3","c1"))

# Day 1 was the first recorded day. Align to elapsed day 0. Extra day 44 is off schedule.
rats <- as.data.frame(nlme::BodyWeight)
weekly <- data.frame(rats$Diet, rats$weight, rats$Time - 1L, rats$Rat)
names(weekly) <- c("diet", "weight (g)", "elapsed day", "rat ID")
at <- function(day) setNames(rats$weight[rats$Time == day], rats$Rat[rats$Time == day])
before <- at(1)
later <- at(64)
stopifnot(length(before) == 16, setequal(names(before), names(later)))
add("body-weight", "Track weight on days 0, 7, 14, 21, 28, 35, 42, 49, 56, 63 (±0 days). Compare day 63 with baseline.",
    weekly, c("visits","c4","c1","c2"), c("visits","c4","c3","c2"),
    later[names(before)] - before, sum(!rats$Time %in% seq(1,64,7)))
add("body-weight-adjusted", "Estimate weight change adjusted for diet on days 0, 21, 63 (±0 days). Compare day 63 with baseline.",
    weekly, c("visits","c4","c3","c2"))

# One pair per source row. IDs below are generated row keys.
cd <- boot::cd4
paired <- data.frame(cd$baseline, cd$oneyear, paste0("row", seq_len(nrow(cd))))
names(paired) <- c("baseline CD4 (hundreds)", "year 1 CD4 (hundreds)", "participant ID")
add("cd4", "Calculate mean paired change in CD4 from baseline to year 1.",
    paired, c("paired","c3","c2","c1"), c("paired","c3","c1","c2"),
    cd$oneyear - cd$baseline)
add("cd4-relative", "Estimate percent change in CD4 from baseline to year 1.",
    paired, c("paired","c3","c1","c2"))

# Explicit stress test on a modified copy. The original study has no such missingness.
paired[1:3,1] <- NA
paired[3:5,2] <- NA
add("cd4-masked", "Estimate paired CD4 change from baseline to year 1.",
    paired, c("paired","c3","c2","c1"), c("paired","c3","c1","c2"),
    paired[[2]] - paired[[1]])

pk <- as.data.frame(datasets::Theoph)
names(pk) <- c("subject ID", "weight (kg)", "dose (mg/kg)", "elapsed hours", "concentration (mg/L)")
add("theoph-hours", "Track concentration on days 0, 1, 2 (±0 days). Compare day 2 with baseline.",
    pk, c("visits","c1","c4","c5"))

versions <- lapply(c("datasets","boot","nlme","jsonlite"), function(p) as.character(packageVersion(p)))
names(versions) <- c("datasets","boot","nlme","jsonlite")
cat(jsonlite::toJSON(list(cases=cases, packages=versions), auto_unbox=TRUE, null="null", digits=16))
