# Numerical validation on public expression data. Export only gene-level statistics.
# Pass the folder containing the two pinned Bioconductor source archives.
suppressPackageStartupMessages(library(Biobase))
suppressPackageStartupMessages(library(limma))
folder <- commandArgs(trailingOnly=TRUE)[1]
gmt <- strsplit(readLines(gzfile("frontend/src/references/pathways.bin")), "\t")
sets <- lapply(gmt, function(row) unique(row[-(1:2)]))
names(sets) <- vapply(gmt, function(row) row[1], character(1))
cohort <- function(name, sha) {
    archive <- file.path(folder, paste0("breastCancer", name, ".tar.gz"))
    stopifnot(digest::digest(file=archive, algo="sha256") == sha)
    path <- sprintf("breastCancer%s/data/%s.rda", name, tolower(name))
    tmp <- tempfile()
    dir.create(tmp)
    untar(archive, files=path, exdir=tmp)
    env <- new.env()
    study <- get(load(file.path(tmp,path), envir=env), envir=env)
    er <- as.numeric(as.character(study$er))
    stopifnot(all(er %in% 0:1))
    # Exclude ambiguous annotations, average probes by symbol before fitting.
    symbols <- as.character(fData(study)$Gene.symbol)
    use <- !is.na(symbols) & grepl("^[A-Za-z][A-Za-z0-9.-]*$", symbols)
    mat <- avereps(exprs(study)[use,], ID=symbols[use])
    fit <- eBayes(lmFit(mat, model.matrix(~er)))
    x <- data.frame(gene=rownames(mat), logFC=fit$coefficients[,2], P.Value=fit$p.value[,2])
    stopifnot(all(is.finite(x$P.Value)), !anyDuplicated(x$gene))
    write.table(x, file.path(folder,paste0(name,".tsv")), sep="\t", quote=FALSE, row.names=FALSE)
    x$adjusted <- p.adjust(x$P.Value, "BH")
    x$call <- ifelse(abs(x$logFC) < 1 | x$adjusted > .05, "Other",
                     ifelse(x$logFC > 0, "Higher", "Lower"))
    write.table(x, file.path(folder,paste0(name,"-genes.tsv")), sep="\t", quote=FALSE, row.names=FALSE)
    bg <- intersect(x$gene, unique(unlist(sets)))
    hits <- intersect(bg, x$gene[x$call != "Other"])
    counts <- function(ids) vapply(sets, function(s) length(intersect(s,ids)), integer(1))
    m <- counts(bg)
    k <- counts(hits)
    p <- phyper(k-1, m, length(bg)-m, length(hits), lower.tail=FALSE)
    ref <- data.frame(name=names(sets), size=m, overlap=k, p=p, q=p.adjust(p,"BH"))
    write.table(ref,file.path(folder,paste0(name,"-reference.tsv")),sep="\t",quote=FALSE,row.names=FALSE)
    cat(name, ncol(mat), nrow(mat), length(bg), length(hits), sum(ref$q<=0.05), "\n")
    print(head(ref[order(p),],8),row.names=FALSE)
}
cohort("TRANSBIG", "1c48bed4ad8a4d8a575ca2fbb9e7f7491bfdd30efe5dcb4f5cc550ae6d5a70a2")
cohort("VDX", "38cc88ceae95175cd36a8a818b361ee5426510a55ee5c21e94175689ac531f6e")
# Check membership independently of the number of hits in each study.
selected <- function(name) {
    d <- read.delim(file.path(folder, paste0(name,"-genes.tsv")))
    d$gene[d$call != "Other"]
}
a <- selected("VDX")
b <- selected("TRANSBIG")
count <- function(hits) vapply(sets, function(s) length(intersect(s,hits)), integer(1))
comparison <- data.frame(name=names(sets), any_hits=count(union(a,b)), shared_hits=count(intersect(a,b)))
write.table(comparison,file.path(folder,"cohort-overlaps.tsv"),sep="\t",quote=FALSE,row.names=FALSE)
