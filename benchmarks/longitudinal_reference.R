# Run from a directory containing the two documented sitar data files.
# Keep only the matched fields. Use the same age interval for both studies.
load("berkeley.rda")
load("heights.rda")
training <- subset(berkeley,sex==2 & age>=8 & age<=16,select=c(id,age,height))
validation <- subset(heights,age>=8 & age<=16,select=c(height,id,age))
stopifnot(!anyDuplicated(training[c("id","age")]),!anyDuplicated(validation[c("id","age")]))
write.csv(training,"training.csv",row.names=FALSE)
write.csv(validation,"validation.csv",row.names=FALSE)
