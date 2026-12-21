import java.io.OutputStream;
import java.security.CodeSigner;
import java.util.*;
import java.util.jar.JarFile;

// Run as a Java source file. JarFile checks signatures as each entry is read.
// Require the same leaf signer set for every payload, including feature modules.
class BundleSigners {
    public static void main(String[] args) throws Exception {
        Set<String> expected = null;
        Set<String> names = new HashSet<>();
        try (var jar = new JarFile(args[0], true)) {
            var entries = jar.entries();
            while (entries.hasMoreElements()) {
                var entry = entries.nextElement();
                String path = entry.getName();
                if (!names.add(path)) throw new SecurityException("Duplicate entry");
                if (entry.isDirectory() || path.matches("(?i)META-INF/(MANIFEST[.]MF|[^/]+[.](SF|RSA|DSA|EC))")) continue;
                try (var stream = jar.getInputStream(entry)) {
                    stream.transferTo(OutputStream.nullOutputStream());
                }
                CodeSigner[] signers = entry.getCodeSigners();
                if (signers == null) throw new SecurityException("Unsigned entry");
                Set<String> found = new TreeSet<>();
                for (var signer : signers) {
                    var leaf = signer.getSignerCertPath().getCertificates().get(0);
                    found.add(Base64.getEncoder().encodeToString(leaf.getEncoded()));
                }
                if (expected == null) expected = found;
                if (!expected.equals(found)) throw new SecurityException("Mixed signers");
            }
        }
        if (expected == null || expected.isEmpty()) throw new SecurityException("No signature");
        expected.forEach(System.out::println);
    }
}
