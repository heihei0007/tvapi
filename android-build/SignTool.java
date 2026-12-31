import com.android.apksig.ApkSigner;
import com.android.apksig.ApkVerifier;
import java.io.File;
import java.io.FileInputStream;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.cert.X509Certificate;
import java.util.*;

public class SignTool {
    public static void main(String[] args) throws Exception {
        File ksFile = new File(args[0]);
        String pass = args[1];
        File inApk = new File(args[2]);
        File outApk = new File(args[3]);
        String alias = args.length > 4 ? args[4] : "tvapi";
        String keyPass = args.length > 5 ? args[5] : pass;

        KeyStore ks = KeyStore.getInstance("JKS");
        FileInputStream fis = new FileInputStream(ksFile);
        ks.load(fis, pass.toCharArray());
        fis.close();
        PrivateKey pk = (PrivateKey) ks.getKey(alias, keyPass.toCharArray());
        X509Certificate cert = (X509Certificate) ks.getCertificate(alias);
        List<X509Certificate> certs = new ArrayList<X509Certificate>();
        certs.add(cert);
        ApkSigner.SignerConfig sc = new ApkSigner.SignerConfig.Builder("CERT", pk, certs).build();
        List<ApkSigner.SignerConfig> scs = new ArrayList<ApkSigner.SignerConfig>();
        scs.add(sc);
        new ApkSigner.Builder(scs)
            .setInputApk(inApk)
            .setOutputApk(outApk)
            .setV1SigningEnabled(true)
            .setV2SigningEnabled(true)
            .setV3SigningEnabled(true)
            .setMinSdkVersion(21)
            .build()
            .sign();
        ApkVerifier.Result r = new ApkVerifier.Builder(outApk).setMinCheckedPlatformVersion(21).build().verify();
        System.out.println("Signature verified=" + r.isVerified() + " v1=" + r.isVerifiedUsingV1Scheme() + " v2=" + r.isVerifiedUsingV2Scheme() + " v3=" + r.isVerifiedUsingV3Scheme());
        if (!r.isVerified() || !r.isVerifiedUsingV1Scheme() || !r.isVerifiedUsingV2Scheme()) {
            throw new RuntimeException("Signature verification failed: " + r.getErrors());
        }
    }
}
