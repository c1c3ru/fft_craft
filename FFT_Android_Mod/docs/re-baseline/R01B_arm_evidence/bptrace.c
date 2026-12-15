// bptrace: tracer ptrace minimo para ARM32 (BKPT one-shot). Diagnostico apenas; nao altera arquivos do ELF.
// uso: bptrace <pid> <base_hex> <nome:off_hex>[,<memoff_hex>...] ...
//   cada breakpoint e one-shot; no hit imprime regs, palavras em base+memoff e 32 palavras de pilha.
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>
#include <signal.h>
#include <dirent.h>
#include <time.h>
#include <sys/ptrace.h>
#include <sys/wait.h>
#include <sys/types.h>
#include <sys/user.h>

#ifndef PTRACE_O_TRACECLONE
#define PTRACE_O_TRACECLONE 8
#endif
#ifndef PTRACE_EVENT_CLONE
#define PTRACE_EVENT_CLONE 3
#endif
#ifndef PTRACE_GETREGS
#define PTRACE_GETREGS 12
#endif
#ifndef PTRACE_SETREGS
#define PTRACE_SETREGS 13
#endif
#ifndef PTRACE_SETOPTIONS
#define PTRACE_SETOPTIONS 0x4200
#endif
#ifndef PTRACE_GETEVENTMSG
#define PTRACE_GETEVENTMSG 0x4201
#endif

#define BKPT_ARM 0xe1200070u
#define MAXBP 16
#define MAXMEM 8

struct bp { char name[48]; unsigned long off, addr; unsigned long orig; int armed; int nmem; unsigned long mem[MAXMEM]; int multi; int hits; int pend; unsigned long tmpo; };
static struct bp bps[MAXBP]; static int nbp;
static pid_t pid; static unsigned long base;

static double now(void){ struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t); return t.tv_sec + t.tv_nsec/1e9; }
static void comm(pid_t tid, char *o, size_t n){ char p[64]; snprintf(p,sizeof p,"/proc/%d/task/%d/comm",pid,tid); FILE*f=fopen(p,"r"); o[0]=0; if(f){ if(fgets(o,n,f)) o[strcspn(o,"\n")]=0; fclose(f);} }
static long peek(pid_t t, unsigned long a, int *ok){ errno=0; long v=ptrace(PTRACE_PEEKDATA,t,(void*)a,0); *ok = (errno==0); return v; }

static void dump(pid_t tid, struct bp *b, struct user_regs *r){
  char c[32]; comm(tid,c,sizeof c);
  printf("[%.3f] HIT %s tid=%d(%s) pc=%#lx (base+%#lx)\n", now(), b->name, tid, c, (unsigned long)r->uregs[15], (unsigned long)r->uregs[15]-base);
  for(int i=0;i<13;i++) printf(" r%d=%#lx", i, (unsigned long)r->uregs[i]);
  printf(" sp=%#lx lr=%#lx (lr-base=%#lx) cpsr=%#lx\n", (unsigned long)r->uregs[13], (unsigned long)r->uregs[14], (unsigned long)r->uregs[14]-base, (unsigned long)r->uregs[16]);
  for(int i=0;i<b->nmem;i++){ int ok; long v=peek(tid, base+b->mem[i], &ok); printf(" mem[base+%#lx]=%s%#lx\n", b->mem[i], ok?"":"ERR ", (unsigned long)v); }
  printf(" stack:"); for(int i=0;i<32;i++){ int ok; long v=peek(tid, r->uregs[13]+4*i, &ok); printf(" %08lx", ok?(unsigned long)v:0xdeadbeefUL); if(i%8==7) printf("\n       "); } printf("\n");
  // heuristica: palavras da pilha/lr dentro de libgl2jni (base..base+0xa00000) listadas como candidatos a retorno
  printf(" lib-ptrs-in-stack:"); for(int i=0;i<256;i++){ int ok; long v=peek(tid, r->uregs[13]+4*i, &ok); if(ok && (unsigned long)v>=base && (unsigned long)v<base+0x342000) printf(" [sp+%#x]=base+%#lx", 4*i, (unsigned long)v-base); } printf("\n");
  fflush(stdout);
}

int main(int argc, char **argv){
  if(argc<4){ fprintf(stderr,"uso\n"); return 2; }
  pid=atoi(argv[1]); base=strtoul(argv[2],0,16);
  for(int i=3;i<argc && nbp<MAXBP;i++){
    char *s=strdup(argv[i]); int mu=(s[0]=='*'); if(mu) s++; char *nm=strtok(s,":"); char *rest=strtok(0,":"); struct bp*b=&bps[nbp++]; b->multi=mu;
    strncpy(b->name,nm,sizeof b->name-1); char *tok=strtok(rest,","); b->off=strtoul(tok,0,16); b->addr=base+b->off;
    while((tok=strtok(0,",")) && b->nmem<MAXMEM) b->mem[b->nmem++]=strtoul(tok,0,16);
  }
  // anexar a todas as threads
  char p[64]; snprintf(p,sizeof p,"/proc/%d/task",pid); DIR*d=opendir(p); struct dirent*e; pid_t tids[512]; int nt=0;
  while(d && (e=readdir(d))){ if(e->d_name[0]=='.') continue; tids[nt++]=atoi(e->d_name); }
  if(d) closedir(d);
  for(int i=0;i<nt;i++){
    if(ptrace(PTRACE_ATTACH,tids[i],0,0)<0){ printf("attach %d falhou: %s\n",tids[i],strerror(errno)); continue; }
    int st; waitpid(tids[i],&st,__WALL);
    ptrace(PTRACE_SETOPTIONS,tids[i],0,(void*)PTRACE_O_TRACECLONE);
  }
  printf("[%.3f] anexado a %d threads, base=%#lx\n", now(), nt, base);
  for(int i=0;i<nbp;i++){ int ok; bps[i].orig=peek(tids[0],bps[i].addr,&ok); if(!ok){ printf("peek bp %s falhou\n",bps[i].name); continue; }
    if(ptrace(PTRACE_POKETEXT,tids[0],(void*)bps[i].addr,(void*)BKPT_ARM)<0){ printf("poke %s falhou: %s\n",bps[i].name,strerror(errno)); continue; }
    bps[i].armed=1; printf(" bp %s @%#lx (base+%#lx) orig=%#lx\n", bps[i].name, bps[i].addr, bps[i].off, bps[i].orig); }
  fflush(stdout);
  for(int i=0;i<nt;i++) ptrace(PTRACE_CONT,tids[i],0,0);
  for(;;){
    int st; pid_t t=waitpid(-1,&st,__WALL);
    if(t<0){ if(errno==EINTR) continue; printf("[%.3f] waitpid fim (%s)\n",now(),strerror(errno)); break; }
    if(WIFEXITED(st)){ printf("[%.3f] tid %d EXIT status=%d\n",now(),t,WEXITSTATUS(st)); if(t==pid){ for(int i=0;i<nbp;i++) printf(" total hits %s = %d\n",bps[i].name,bps[i].hits); } fflush(stdout); if(t==pid) break; continue; }
    if(WIFSIGNALED(st)){ printf("[%.3f] tid %d MORTO por sinal %d\n",now(),t,WTERMSIG(st)); fflush(stdout); if(t==pid) break; continue; }
    if(!WIFSTOPPED(st)) continue;
    int sig=WSTOPSIG(st); int ev=st>>16;
    if(sig==SIGTRAP && ev==PTRACE_EVENT_CLONE){ unsigned long nt2=0; ptrace(PTRACE_GETEVENTMSG,t,0,&nt2); ptrace(PTRACE_CONT,t,0,0); /* o novo tid para com SIGSTOP e e tratado abaixo */ continue; }
    if(sig==SIGSTOP){ ptrace(PTRACE_SETOPTIONS,t,0,(void*)PTRACE_O_TRACECLONE); ptrace(PTRACE_CONT,t,0,0); continue; }
    if(sig==SIGTRAP){
      struct user_regs r; if(ptrace(PTRACE_GETREGS,t,0,&r)<0){ ptrace(PTRACE_CONT,t,0,0); continue; }
      int hit=0;
      for(int i=0;i<nbp;i++) if(bps[i].pend && r.uregs[15]==bps[i].addr+4){ /* passo seguinte: re-arma o bp original */
        ptrace(PTRACE_POKETEXT,t,(void*)(bps[i].addr+4),(void*)bps[i].tmpo); ptrace(PTRACE_POKETEXT,t,(void*)bps[i].addr,(void*)BKPT_ARM); bps[i].pend=0; hit=1; break; }
      if(!hit) for(int i=0;i<nbp;i++) if(bps[i].armed && r.uregs[15]==bps[i].addr){
        bps[i].hits++;
        if(bps[i].hits<=3) dump(t,&bps[i],&r);
        else if(bps[i].hits<=400){ printf("[%.3f] hit#%d %s tid=%d r0=%#lx r1=%#lx r3=%#lx m_iMode=", now(), bps[i].hits, bps[i].name, t, (unsigned long)r.uregs[0], (unsigned long)r.uregs[1], (unsigned long)r.uregs[3]); { int ok; long v=peek(t, base+bps[i].mem[0], &ok); printf("%#lx\n",(unsigned long)v);} fflush(stdout); }
        ptrace(PTRACE_POKETEXT,t,(void*)bps[i].addr,(void*)bps[i].orig);
        if(bps[i].multi){ int ok; bps[i].tmpo=peek(t,bps[i].addr+4,&ok); ptrace(PTRACE_POKETEXT,t,(void*)(bps[i].addr+4),(void*)BKPT_ARM); bps[i].pend=1; }
        else bps[i].armed=0;
        hit=1; break; }
      ptrace(PTRACE_CONT,t,0,0); continue;
    }
    if(sig==SIGSEGV||sig==SIGABRT||sig==SIGBUS||sig==SIGILL||sig==SIGFPE){
      struct user_regs r; ptrace(PTRACE_GETREGS,t,0,&r); char c[32]; comm(t,c,sizeof c);
      printf("[%.3f] SINAL %d em tid=%d(%s) pc=%#lx (base+%#lx) lr=%#lx (base+%#lx)\n",now(),sig,t,c,(unsigned long)r.uregs[15],(unsigned long)r.uregs[15]-base,(unsigned long)r.uregs[14],(unsigned long)r.uregs[14]-base);
      fflush(stdout);
    }
    ptrace(PTRACE_CONT,t,0,(void*)(long)sig);
  }
  return 0;
}
