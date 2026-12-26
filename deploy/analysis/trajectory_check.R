# Binary input contains pairs (outcome, standardized predictor) in source order.
options(warn = 2)
args <- commandArgs(trailingOnly = TRUE)
n <- as.integer(args[1])
degree <- as.integer(args[2])
stopifnot(degree %in% c(1L, 2L), n >= 30L, n <= 500000L)
a <- matrix(readBin("pairs.bin", "double", n = 2L*n, endian = "little"), ncol = 2, byrow = TRUE)
stopifnot(nrow(a) == n, all(is.finite(a)))
x <- a[,2]
design <- cbind(1, x)
if (degree == 2L) design <- cbind(design, x*x)
fit <- lm.fit(design, a[,1])
stopifnot(fit$rank == ncol(design))
h <- rowSums(qr.Q(fit$qr)^2)
# Python checks every row before computing leave-one-out errors and dispatching a new fit.
writeBin(c(fit$coefficients, fit$residuals, h), "diagnostics.bin", endian = "little")
cat(as.character(getRversion()))
