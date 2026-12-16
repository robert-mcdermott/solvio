# External gold values come from the GWAS Catalog hm_* columns. Never compute a
# sign flip from the submitted effect allele when determining expected betas.
options(digits = 17)
read_region <- function(path) {
  x <- read.delim(path, colClasses = "character", quote = "", na.strings = "NA")
  stopifnot(all(x$hm_chrom == "2"), all(as.integer(x$hm_pos) >= 191000000),
            all(as.integer(x$hm_pos) <= 193000000))
  fields <- c("hm_rsid", "hm_pos", "hm_effect_allele", "hm_other_allele",
              "hm_beta", "effect_allele", "other_allele", "beta", "p_value")
  y <- x[complete.cases(x[fields]) & grepl("^rs[1-9][0-9]*$", x$hm_rsid), fields]
  for (key in grep("allele", names(y), value = TRUE)) {
    y[[key]] <- toupper(y[[key]])
    y <- y[grepl("^[ACGT]$", y[[key]]), ]
  }
  # Exclude every copy of a non-unique identifier or coordinate before matching.
  unique_key <- function(z) !(duplicated(z) | duplicated(z, fromLast = TRUE))
  y <- y[unique_key(y$hm_rsid) & unique_key(y$hm_pos), ]
  stopifnot(all(as.numeric(y$p_value) > 0), all(is.finite(as.numeric(y$beta))),
            all(is.finite(as.numeric(y$hm_beta))))
  names(y) <- c("rsid","bp","ea","other","beta","submitted_ea","submitted_other",
                "submitted_beta","p")
  y$chr <- 2
  y
}
args <- commandArgs(TRUE)
a <- read_region(args[1])
b <- read_region(args[2])
shared <- merge(a,b,by="rsid")
stopifnot(nrow(shared)>0, all(shared$bp.x==shared$bp.y),
          all(shared$ea.x==shared$ea.y), all(shared$other.x==shared$other.y))
shared$ambiguous <- paste0(shared$ea.x,shared$other.x) %in% c("AT","TA","GC","CG")
shared$direction <- ifelse(as.numeric(shared$beta.x)*as.numeric(shared$beta.y)==0,
                           "neutral",ifelse(sign(as.numeric(shared$beta.x))==
                           sign(as.numeric(shared$beta.y)), "same","opposite"))
for (table in list(a,b,shared)) {
  write.table(table,file="",sep="\t",row.names=FALSE,quote=FALSE)
  cat("\n")
}
