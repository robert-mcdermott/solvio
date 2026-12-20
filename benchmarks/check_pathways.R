# Independent check of the complete exported family on the browser fixture.
folder <- commandArgs(trailingOnly=TRUE)[1]
x <- read.delim(file.path(folder, "example.tsv"), row.names=1)
results <- read.csv(file.path(folder, "pathways.csv"))
gmt <- strsplit(readLines(gzfile("frontend/src/references/pathways.bin")), "\t")
sets <- lapply(gmt, function(row) unique(row[-(1:2)]))
names(sets) <- vapply(gmt, function(row) row[1], character(1))
stopifnot(setequal(names(sets), results$Set), length(sets) == nrow(results))
sets <- sets[results$Set]
background <- intersect(rownames(x), unique(unlist(sets)))
effect <- rowMeans(x[background,grep("^Case", names(x))]) - rowMeans(x[background,grep("^Control", names(x))])
hits <- background[abs(effect) >= 1]
count <- function(ids) vapply(sets, function(s) length(intersect(s,ids)), integer(1))
m <- count(background)
k <- count(hits)
p <- phyper(k-1, m, length(background)-m, length(hits), lower.tail=FALSE)
stopifnot(all(m == results$Mapped.size), all(k == results$Overlap),
          all(abs(results$Upper.tail.p/p - 1) < 1e-7),
          all(abs(results$BH.adjusted.p/p.adjust(p,"BH") - 1) < 1e-7))
