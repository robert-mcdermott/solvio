# Matched public teaching data. Export only the two measurements, never row names.
out <- commandArgs(trailingOnly = TRUE)[1]
load(file.path(out, "breast.TCGA.rda"))
d <- breast.TCGA$data.train
stopifnot(!is.null(rownames(d$mrna)), !anyDuplicated(rownames(d$mrna)),
          identical(rownames(d$mrna), rownames(d$protein)))
pair <- function(name, x, y) {
  tab <- data.frame(mrna = d$mrna[, x], protein = d$protein[, y])
  names(tab) <- c(paste(x, "mRNA"), paste(y, "protein"))
  write.csv(tab, file.path(out, paste0(name, ".csv")), row.names = FALSE)
  list(x = x, y = y, n = sum(complete.cases(tab)),
       pearson = cor(tab, use = "complete.obs")[1,2],
       spearman = cor(tab, method = "spearman", use = "complete.obs")[1,2])
}
jsonlite::write_json(list(cellcycle = pair("cellcycle", "CCNA2", "Cyclin_B1"),
                         epithelial = pair("epithelial", "KRT8", "E-Cadherin")),
                     file.path(out, "reference.json"), auto_unbox = TRUE, digits = NA)
