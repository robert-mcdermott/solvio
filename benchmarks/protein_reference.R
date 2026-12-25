# Independent numerical oracle for the public proDA LFQ example.
options(digits = 16)
d <- read.delim(commandArgs(trailingOnly = TRUE)[1], quote = "", check.names = FALSE)
keep <- !apply(d[c("Only.identified.by.site","Reverse","Potential.contaminant")], 1,
               function(x) any(x == "+", na.rm = TRUE))
x <- as.matrix(d[keep, startsWith(names(d), "LFQ.intensity.")])
x[x == 0] <- NA_real_
x <- log2(x)
stopifnot(all(dim(x) == c(120,36)))
if ("--center" %in% commandArgs(trailingOnly = TRUE))
  x <- sweep(x, 2, apply(x, 2, median, na.rm = TRUE), "-")
groups <- split(seq_len(ncol(x)), sub("\\.[0-9]+$", "", colnames(x)))
stopifnot(length(groups) == 12, all(lengths(groups) == 3))
for (i in seq_len(ncol(x))) {
  v <- na.omit(x[,i])
  cat("sample", i, length(v), quantile(v, c(.25,.5,.75)), "\n")
}
for (pair in combn(seq_along(groups), 2, simplify = FALSE)) {
  a <- groups[[pair[1]]]
  b <- groups[[pair[2]]]
  result <- t(apply(x, 1, function(row) {
    left <- na.omit(row[a])
    right <- na.omit(row[b])
    counts <- c(length(left),length(right))
    if (min(counts) < 2) return(c(counts,NA,NA,NA))
    c(counts, mean(c(mean(left),mean(right))), mean(right)-mean(left),
      t.test(right,left,var.equal=FALSE)$p.value)
  }))
  accepted <- which(!is.na(result[,5]))
  adj <- rep(NA_real_,nrow(x))
  adj[accepted] <- p.adjust(result[accepted,5],"BH")
  cat("pair", c(a,b), "\n")
  write.table(cbind(which(keep),result,adj),quote=FALSE,row.names=FALSE,col.names=FALSE)
}
