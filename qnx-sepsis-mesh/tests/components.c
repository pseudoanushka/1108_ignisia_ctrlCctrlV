#include "rules.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/utsname.h>

int main(void) {
    struct utsname guest;
    assert(uname(&guest)==0);
    printf("GUEST %s %s %s\n",guest.sysname,guest.release,guest.machine);
    static sepsis_ring_t ring;
    static bed_snapshot b, copy;
    vitals_sample_t v={.patient_id=1,.gcs=NAN};
    for (int i=0;i<40;i++) v.fields[i]=NAN;
    assert(!strcmp(assess(&v).level,"UNKNOWN"));
    v.sbp=100; v.resp=22;
    assert(assess(&v).qsofa==2 && assess(&v).qsofa_known==2);
    assert(!strcmp(assess(&v).level,"CRITICAL"));
    v.hr=91; v.temp=38.1; v.wbc=3; v.lactate=2;
    assert(assess(&v).sirs==4 && assess(&v).shock==1);
    atomic_store(&ring.seq,1);
    assert(snapshot(&ring,&copy)<0);
    atomic_store(&ring.seq,2);
    FILE *expected=fopen("/proc/boot/expected","r");
    assert(expected);
    int reset, rows=0;
    while (scanf("%d",&reset)==1) {
        if (reset) memset(&b,0,sizeof b);
        for (int i=0;i<40;i++) {
            char field[80];
            assert(scanf("%79s",field)==1);
            v.fields[i]=!strcmp(field,"NA")?NAN:strtod(field,NULL);
        }
        v.icu_hour=(uint32_t)v.iculos;
        assert(!append_hour(&b,&v));
        assert(append_hour(&b,&v)<0);
        publish(&ring,&b);
        assert(!snapshot(&ring,&copy) && copy.count<=12);
        risk_result score;
        assert(!risk_step(&copy.prior,latest(&copy)->fields,&score));
        char line[512];
        double raw,p;
        assert(fgets(line,sizeof line,expected) && sscanf(line,"%lf %lf",&raw,&p)==2);
        assert(fabs(score.raw-raw)<1e-9 && fabs(score.calibrated-p)<1e-9);
        rows++;
    }
    assert(rows==216);
    printf("COMPONENTS_OK %d\n",rows);
    return 0;
}
