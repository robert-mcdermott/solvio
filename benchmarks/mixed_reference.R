# Rscript --vanilla mixed_reference.R output-directory
# Controlled missingness for testing, not an assertion about the original cohort.
if (!requireNamespace("nlme",quietly=TRUE)) quit(status=77)
root <- commandArgs(trailingOnly=TRUE)[1]
dir.create(root,recursive=TRUE,showWarnings=FALSE)
d <- as.data.frame(nlme::Orthodont)
write.csv(d,file.path(root,"full.csv"),row.names=FALSE)
d$distance[(d$age==14 & d$Subject %in% c("M01","M02","M03","F06","F07","F09")) |
           (d$age==10 & d$Subject %in% c("M04","F01"))] <- NA
write.csv(d,file.path(root,"partial.csv"),row.names=FALSE)
