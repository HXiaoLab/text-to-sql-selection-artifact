# Optional second implementation. R plus jsonlite. Pass the recorded directory.
args <- commandArgs(trailingOnly=TRUE)
stopifnot(length(args)==1)
folder <- args[1]
doc <- function(x) jsonlite::fromJSON(x,simplifyVector=FALSE)
f32 <- function(x) readBin(writeBin(as.double(x),raw(),size=4),"double",n=length(x),size=4)
items <- lapply(readLines(file.path(folder,"services.jsonl"),encoding="UTF-8"),doc)
report <- doc(file.path(folder,"report.json"))
key <- function(i,a) paste(i,a,sep="/")
bounds <- doc(file.path(folder,"power.json"))$blocks
accept <- vapply(Filter(function(r) length(r$flags)==0,bounds),function(r) key(r$id,r$attempt),"")
groups <- split(items,vapply(items,function(r) key(r$id,r$attempt),""))
rates <- list()
arms <- c("Full","G","R")
n <- 0
for(i in accept){
    records <- groups[[i]]
    ref <- records[[1]]
    prior <- vapply(ref$header,function(r) r$prior,0)
    logp <- unlist(ref$logp)
    scores <- f32(prior+logp)
    ranking <- order(-scores,seq_along(scores))-1L
    stopifnot(identical(as.integer(unlist(ref$ranking)),as.integer(ranking)),ref$target==ranking[1])
    native <- ref$header[[ranking[1]+1L]]
    data <- records[-1L]
    for(r in data){
        j <- r$selected+1L
        slot <- ref$header[[j]]
        stopifnot(slot$sql==r$delivered_sha,identical(unname(unlist(r$logp)),unname(logp[unlist(r$trace)+1L])) ||
                  r$V==0, length(r$trace)==r$V)
        stopifnot(slot$sql==native$sql || (r$arm=="G" && identical(slot$output,native$output)))
        n <- n+1
    }
    rates[[i]] <- vapply(arms,function(arm){
        r <- Filter(function(item) item$arm==arm, data)
        stopifnot(length(r)==2)
        mean(vapply(r,function(row) row$ms,0))
    },0)
}
times <- do.call(rbind,rates)
primary <- c(Full_minus_G=mean(times[,"Full"]-times[,"G"]),
             Full_minus_R=mean(times[,"Full"]-times[,"R"]),
             R_minus_G=mean(times[,"R"]-times[,"G"]))
for(name in names(primary)) stopifnot(abs(primary[name]-report$contrasts[[name]]$mean_ms)<1e-9)
stopifnot(n==report$timed_services)
cat(sprintf("Independently verified %d complete deliveries in %d question blocks.\n",n,nrow(times)))
print(primary,digits=10)
