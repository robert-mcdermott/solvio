# Numerical regression only. No clinical interpretation or sample metadata export.
if (!requireNamespace("ALL", quietly=TRUE) || !requireNamespace("limma", quietly=TRUE))
    quit(status=77)
suppressPackageStartupMessages(library(ALL))
data(ALL)
out <- commandArgs(trailingOnly=TRUE)[1]
group <- as.character(ALL$mol.biol)
b <- startsWith(as.character(ALL$BT), "B")
reference <- which(b & group == "ALL1/AF4")
comparison <- which(b & group == "BCR/ABL")
x <- exprs(ALL)[,c(reference,comparison)]
stopifnot(all(dim(x) == c(12625,47)), length(reference) == 10, all(is.finite(x)))
colnames(x) <- c(paste0("ALL1_AF4_",seq_along(reference)),
                 paste0("BCR_ABL_",seq_along(comparison)))
write.table(data.frame(feature=rownames(x),x),file.path(out,"matrix.tsv"),
            sep="\t",quote=FALSE,row.names=FALSE)
design <- model.matrix(~ I(seq_len(ncol(x)) > length(reference)))
fit <- limma::eBayes(limma::lmFit(x,design))
p <- fit$p.value[,2]
ref <- data.frame(feature=rownames(x),effect=fit$coefficients[,2],p=p,bh=p.adjust(p,"BH"))
write.table(ref,file.path(out,"reference.tsv"),sep="\t",quote=FALSE,row.names=FALSE)
