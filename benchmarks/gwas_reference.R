# Independent regional reference. The calling harness checks SHA-256 before loading.
stopifnot(identical(load(commandArgs(TRUE)[1]), "SLE_gwas_sub"))
d <- SLE_gwas_sub
stopifnot(nrow(d) == 1990, all(is.finite(d$p)), all(d$p > 0))
d <- d[order(d$p, method = "radix"), ]
d$height <- -log10(d$p)
d$expected <- -log10(ppoints(nrow(d), a = 0.5))
d$nearby <- vapply(seq_len(nrow(d)), function(i)
  sum(d$chrom == d$chrom[i] & abs(d$pos - d$pos[i]) <= 50000), integer(1))
options(digits = 17)
write.table(d, file = "", sep = "\t", quote = FALSE, row.names = FALSE)
