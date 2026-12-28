// secnetperf has no options for some of these settings, so we use our own
// main function with MsQuic's perf library.

#include "SecNetPerf.h"

int main(int argc, char* argv[]) {
    CxPlatSystemLoad();
    CXPLAT_FRE_ASSERT(QUIC_SUCCEEDED(CxPlatInitialize()));

    MsQuic = new MsQuicApi; // never closed, since that would reset the global settings
    // The default of 16 MiB would limit the client's downloads to 16 MiB per RTT.
    // quic-go/perf uses 1 GiB as well.
    MsQuicSettings().SetConnFlowControlWindow(1 << 30).SetGlobal();
    // MsQuic assumes 1 GiB of memory (https://github.com/microsoft/msquic/pull/6596),
    // so the server would start sending Retry at about 30 concurrent handshakes.
    MsQuicGlobalSettings().SetRetryMemoryLimit(UINT16_MAX).Set();

    QUIC_CERTIFICATE_FILE Certificate{"/opt/msquic/key.pem", "/opt/msquic/cert.pem"};
    QUIC_CREDENTIAL_CONFIG Credential{};
    Credential.Type = QUIC_CREDENTIAL_TYPE_CERTIFICATE_FILE;
    Credential.CertificateFile = &Certificate;
    // quic-go's server picks AES-128-GCM, but MsQuic's would pick AES-256-GCM.
    Credential.Flags |= QUIC_CREDENTIAL_FLAG_SET_ALLOWED_CIPHER_SUITES;
    Credential.AllowedCipherSuites = QUIC_ALLOWED_CIPHER_SUITE_AES_128_GCM_SHA256;

    CxPlatEvent StopEvent{true};
    QUIC_STATUS Status = QuicMainStart(argc, argv, &StopEvent.Handle, &Credential);
    if (QUIC_SUCCEEDED(Status)) {
        Status = QuicMainWaitForCompletion();
    }
    QuicMainFree();
    return Status;
}
