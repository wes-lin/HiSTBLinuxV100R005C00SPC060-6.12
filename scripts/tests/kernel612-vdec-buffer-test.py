#!/usr/bin/env python3
"""Test real VDEC external-buffer batch commit/rollback with the DMA importer."""
from pathlib import Path
import ast
import subprocess
import tempfile

sdk = Path(__file__).resolve().parents[2]
source = (sdk / 'source/msp/drv/vdec/vdec_v2.0/drv_vdec_intf_k.c').read_bytes().decode('latin1')
tree = ast.parse((sdk / 'scripts/tests/kernel612-vdec-dmabuf-test.py').read_text())
mock = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == 'mock' for t in n.targets))
a = source.index('static HI_S32 VDEC_DRV_ION_Mmap(VDEC_ION_BUF_S *pIonBuf)')
importer = source[a:source.index('\n#else', a)]
a = source.index('static HI_S32 VDEC_Chan_SetExtBuffer(')
a = source.index('        for (i = 0; i < pstBufferAttr->u32BufNum', a)
z = source.index('static HI_S32 VDEC_Chan_SetFrameBufferMode(', a)
# Include the actual staged loop, final list commit and rollback label.
body = source[a:z]
extra = r'''
#include <stdlib.h>
#include <string.h>
#define KERNEL_VERSION(a,b,c) (((a)<<16)|((b)<<8)|(c))
#define LINUX_VERSION_CODE KERNEL_VERSION(6,12,0)
#define HI_FALSE 0
#define HI_ERR_BM_NO_MEMORY (-12)
#define MAX_VDEC_EXT_BUF_NUM 16
#define HI_SIZE_T uintptr_t
#define HI_DRV_VDEC_BUF_STATE_IN_VDEC_EMPTY 0
#define HI_ERR_VDEC(...) ((void)0)
#define BUFMNG_SpinLockIRQ(p) ((void)(p))
#define BUFMNG_SpinUnLockIRQ(p) ((void)(p))
struct list_head { struct list_head *next, *prev; };
#define LIST_HEAD(name) struct list_head name = {&name, &name}
#define list_entry(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define list_for_each_safe(p,n,h) for(p=(h)->next,n=p->next;p!=(h);p=n,n=p->next)
static void list_add_tail(struct list_head *n, struct list_head *h)
{ n->prev=h->prev; n->next=h; h->prev->next=n; h->prev=n; }
static void list_del_init(struct list_head *n)
{ n->prev->next=n->next; n->next->prev=n->prev; n->next=n->prev=n; }
static void list_splice_tail_init(struct list_head *s, struct list_head *h)
{ if(s->next==s)return; h->prev->next=s->next; s->next->prev=h->prev;
 s->prev->next=h; h->prev=s->prev; s->next=s->prev=s; }
typedef struct { char bytes[512]; } HI_DRV_VIDEO_FRAME_S;
struct buf { unsigned u32StartPhyAddr, u32Size; unsigned char *pu8StartVirAddr; };
typedef struct { struct buf VDECBuf_frm, VDECBuf_meta; int enFrameBufferState;
 unsigned u32Stride; bool bBufUsed; VDEC_ION_BUF_S VDECBuf_meta_priv;
 struct list_head node; } BUFMNG_VPSS_NODE_S;
struct attrs { unsigned u32BufNum,u32BufSize,u32MetaBufSize,u32PrivOffset_meta,u32Stride;
 unsigned u32PhyAddr_meta[16],u32PhyAddr[16],s32MetadataBufFd[16]; uint64_t u64UsrVirAddr[16]; };
struct pool { int stUnAvailableListLock; unsigned u32BufNum;
 struct list_head stVpssBufAvailableList; };
static int allocations, attempts, fail_after;
static void *allocate(size_t size)
{ if(fail_after && ++attempts==fail_after)return NULL;
 void *p=calloc(1,size);assert(p);allocations++;return p; }
static void release(void *p) { assert(allocations>0);allocations--;free(p); }
#define HI_VMALLOC_BUFMNG(n) allocate(n)
#define HI_VFREE_BUFMNG(p) release(p)
static int batch(struct attrs *pstBufferAttr, struct pool *pstBufVpssInst)
{
 unsigned i;
 int s32Ret=HI_SUCCESS;
 BUFMNG_VPSS_NODE_S *pstBufNode,*pstTarget;
 struct list_head *pos,*n;
 VDEC_ION_BUF_S stVdecMetaPriv;
 LIST_HEAD(staged_buffers);
 {
'''
tests = r'''
static void clear(struct pool *p)
{
 struct list_head *pos,*n;
 list_for_each_safe(pos,n,&p->stVpssBufAvailableList) {
  BUFMNG_VPSS_NODE_S *node=list_entry(pos,BUFMNG_VPSS_NODE_S,node);
  list_del_init(pos);VDEC_DRV_ION_Unmap(&node->VDECBuf_meta_priv);release(node);
 }
 p->u32BufNum=0;
}
int main(void)
{
 struct attrs a={.u32BufNum=3,.u32BufSize=4096,.u32MetaBufSize=512,.u32PrivOffset_meta=4096};
 struct pool p={0};p.stVpssBufAvailableList=(struct list_head){&p.stVpssBufAvailableList,&p.stVpssBufAvailableList};
 for(int i=0;i<3;i++){a.s32MetadataBufFd[i]=4;a.u32PhyAddr_meta[i]=0x1000+i*4096;}
 for(fail_after=1;fail_after<=3;fail_after++) {
  attempts=0;assert(batch(&a,&p)==HI_ERR_BM_NO_MEMORY);
  assert(!allocations&&!refs&&!maps&&!access&&!p.u32BufNum);
  assert(p.stVpssBufAvailableList.next==&p.stVpssBufAvailableList);
 }
 fail_after=0;mode=3;assert(batch(&a,&p)==HI_FAILURE);
 assert(!allocations&&!refs&&!maps&&!access&&!p.u32BufNum);
 mode=0;a.u32MetaBufSize=8;assert(batch(&a,&p)==HI_FAILURE);
 assert(!allocations&&!refs&&!maps&&!access&&!p.u32BufNum);
 a.u32MetaBufSize=512;assert(batch(&a,&p)==HI_SUCCESS);
 assert(p.u32BufNum==3&&allocations==3&&refs==3&&maps==3&&access==3);
 fail_after=2;attempts=0;assert(batch(&a,&p)==HI_ERR_BM_NO_MEMORY);
 assert(p.u32BufNum==3&&allocations==3&&refs==3&&maps==3&&access==3);
 clear(&p);assert(!allocations&&!refs&&!maps&&!access);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='kernel612-vdec-buffer-') as directory:
    test = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    test.write_text(mock + importer + extra + body + tests)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-no-pie', str(test), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: VDEC external-buffer batch commit, failure rollback and preservation of existing buffers (ASan/UBSan)')
