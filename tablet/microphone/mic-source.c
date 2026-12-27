/* Loaded by the unprivileged module worker. PCM never crosses the
 * control channel. Only the module's USB writer inherits the peer socket. */
#include <aaudio/AAudio.h>
#include <jni.h>
#include <stdint.h>
#include <sys/resource.h>
#include <unistd.h>
#include <sys/socket.h>
#include <errno.h>
#include <poll.h>

static AAudioStream *stream;
static int32_t port;
enum { PCM_SOCKET=3 };

/* One SOCK_SEQPACKET message per 10 ms period. Never block capture on USB. */
JNIEXPORT jboolean JNICALL Java_MicSession_send(JNIEnv *env,jclass cls,jbyteArray src) {
    (void)cls;
    int16_t block[480];
    if (!stream || !src || (*env)->GetArrayLength(env,src)!=(jsize)sizeof block) return JNI_FALSE;
    (*env)->GetByteArrayRegion(env,src,0,sizeof block,(jbyte *)block);
    struct pollfd p={.fd=PCM_SOCKET,.events=POLLOUT};
    int ok=poll(&p,1,75)>0 && (p.revents&POLLOUT) &&
        send(PCM_SOCKET,block,sizeof block,MSG_DONTWAIT|MSG_NOSIGNAL)==sizeof block;
    for (size_t i=0;i<480;++i) ((volatile int16_t *)block)[i]=0;
    return ok ? JNI_TRUE : JNI_FALSE;
}

static void finish(void) {
    if (stream) {
        AAudioStream_requestStop(stream);
        AAudioStream_close(stream);
    }
    stream=NULL;
    port=0;
}

JNIEXPORT jboolean JNICALL Java_MicSession_begin(JNIEnv *env,jclass cls,jint id) {
    (void)env; (void)cls;
    struct rlimit no_core={0,0};
    if (id<=0 || getuid()!=2000 || stream || setrlimit(RLIMIT_CORE,&no_core)) return JNI_FALSE;
    int type=0;
    socklen_t len=sizeof type;
    if (getsockopt(PCM_SOCKET,SOL_SOCKET,SO_TYPE,&type,&len) || type!=SOCK_SEQPACKET) return JNI_FALSE;
    AAudioStreamBuilder *builder=NULL;
    if (AAudio_createStreamBuilder(&builder)!=AAUDIO_OK) return JNI_FALSE;
    AAudioStreamBuilder_setDirection(builder,AAUDIO_DIRECTION_INPUT);
    AAudioStreamBuilder_setPackageName(builder,"com.android.shell");
    AAudioStreamBuilder_setInputPreset(builder,AAUDIO_INPUT_PRESET_UNPROCESSED);
    AAudioStreamBuilder_setFormat(builder,AAUDIO_FORMAT_PCM_I16);
    AAudioStreamBuilder_setSampleRate(builder,48000);
    AAudioStreamBuilder_setChannelCount(builder,1);
    AAudioStreamBuilder_setSharingMode(builder,AAUDIO_SHARING_MODE_SHARED);
    AAudioStreamBuilder_setPerformanceMode(builder,AAUDIO_PERFORMANCE_MODE_LOW_LATENCY);
    AAudioStreamBuilder_setDeviceId(builder,id);
    aaudio_result_t status=AAudioStreamBuilder_openStream(builder,&stream);
    AAudioStreamBuilder_delete(builder);
    if (status!=AAUDIO_OK || !stream) { finish(); return JNI_FALSE; }
    port=id;
    if (AAudioStream_getChannelCount(stream)!=1 || AAudioStream_getSampleRate(stream)!=48000 ||
        AAudioStream_getFormat(stream)!=AAUDIO_FORMAT_PCM_I16 ||
        AAudioStream_getInputPreset(stream)!=AAUDIO_INPUT_PRESET_UNPROCESSED ||
        AAudioStream_getDirection(stream)!=AAUDIO_DIRECTION_INPUT ||
        AAudioStream_requestStart(stream)!=AAUDIO_OK) {finish();return JNI_FALSE;}
    return JNI_TRUE;
}

JNIEXPORT jboolean JNICALL Java_MicSession_fill(JNIEnv *env,jclass cls,jbyteArray dest) {
    (void)cls;
    int16_t data[480]={0};
    if (!stream || !dest || (*env)->GetArrayLength(env,dest)!=(jsize)sizeof data) return JNI_FALSE;
    int count=0;
    for(int attempt=0;attempt<3 && count<480;attempt++) {
        int n=AAudioStream_read(stream,data+count,480-count,80000000);
        if (n<0 || n>480-count || (n && AAudioStream_getDeviceId(stream)!=port)) break;
        count+=n;
    }
    if (count==480) (*env)->SetByteArrayRegion(env,dest,0,sizeof data,(const jbyte *)data);
    for (int i=0;i<480;i++) ((volatile int16_t *)data)[i]=0;
    return count==480 ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL Java_MicSession_end(JNIEnv *env,jclass cls) {
    (void)env; (void)cls; finish();
}
