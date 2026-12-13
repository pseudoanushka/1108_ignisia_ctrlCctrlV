#include "shared_ring.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

static const char header[] =
    "HR|O2Sat|Temp|SBP|MAP|DBP|Resp|EtCO2|BaseExcess|HCO3|FiO2|pH|PaCO2|SaO2|AST|BUN|"
    "Alkalinephos|Calcium|Chloride|Creatinine|Bilirubin_direct|Glucose|Lactate|Magnesium|"
    "Phosphate|Potassium|Bilirubin_total|TroponinI|Hct|Hgb|PTT|WBC|Fibrinogen|Platelets|"
    "Age|Gender|Unit1|Unit2|HospAdmTime|ICULOS|SepsisLabel";

static int parse(char *line, vitals_sample_t *v) {
    char *p=line;
    for (int i=0;i<40;i++) {
        char *end=strchr(p,'|');
        if (!end || end==p) return -1;
        *end=0;
        if (!strcmp(p,"NaN")) v->fields[i]=NAN;
        else {
            char *tail;
            errno=0;
            v->fields[i]=strtod(p,&tail);
            if (errno || *tail || !isfinite(v->fields[i])) return -1;
        }
        p=end+1;
    }
    if ((strcmp(p,"0") && strcmp(p,"1")) || !(v->iculos>=1 && v->iculos<=UINT32_MAX)
        || floor(v->iculos)!=v->iculos) return -1;
    v->icu_hour=(uint32_t)v->iculos;
    v->gcs=NAN;
    return 0; /* never transmit the outcome */
}

int main(int argc,char **argv) {
    if (argc<2 || argc>3) return 2;
    char *end;
    double seconds=strtod(argc==3?argv[2]:"1",&end);
    if (*end || !(seconds>=0.01 && seconds<=3600)) return 2;
    FILE *f=fopen(argv[1],"r");
    if (!f) { perror("input"); return 1; }
    int fd=open(DEVICE "ingest",O_WRONLY);
    if (fd<0) { perror("ingest"); return 1; }
    char line[4096];
    unsigned n=0;
    vitals_sample_t v={.patient_id=1,.replay_interval_ms=(uint32_t)ceil(seconds*1000)};
    while (fgets(line,sizeof line,f)) {
        if (!strchr(line,'\n') && !feof(f)) return 2;
        line[strcspn(line,"\r\n")]=0;
        if (!n++) { if (strcmp(header,line)) return 2; continue; }
        if (parse(line,&v)) { fprintf(stderr,"invalid row %u\n",n); return 2; }
        if (write(fd,&v,sizeof v)!=sizeof v) { perror("write"); return 1; }
        struct timespec pause={(time_t)seconds,(long)((seconds-(time_t)seconds)*1e9)};
        while (nanosleep(&pause,&pause) && errno==EINTR) {}
    }
    close(fd);
    return ferror(f) || n<2;
}
