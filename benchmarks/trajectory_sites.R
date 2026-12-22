# Public US Sustaining Effects panel. Reserve schools by sorted ID before fitting.
d <- read.csv("egsingle.csv")
stopifnot(nrow(d)==7230,!anyDuplicated(d[c("childid","year")]))
sites <- sort(unique(d$schoolid))
panel <- data.frame(id=d$childid,year=d$year,math=d$math,sex=d$female,site=d$schoolid)
write.csv(panel[panel$site %in% sites[6:15],],"development.csv",row.names=FALSE)
write.csv(panel[panel$site %in% sites[1:5],c("site","sex","math","id","year")],"heldout.csv",row.names=FALSE)
