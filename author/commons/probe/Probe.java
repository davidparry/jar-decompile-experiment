import org.apache.commons.codec.digest.HmacAlgorithms;
import org.apache.commons.codec.digest.HmacUtils;
import org.apache.commons.math3.util.ArithmeticUtils;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.HexFormat;

/**
 * Line protocol for commons/check_library.py. Strings travel hex-encoded so whitespace survives.
 * In:  "a x y" | "h hex(key) hex(message)" | "t epochMillis hex(word) sum"
 * Out: "ok hex(result)" | "err ExceptionClass ArithmeticException?" | "split static modern"
 */
public class Probe {

    public static void main(String[] args) throws Exception {
        HexFormat hex = HexFormat.of();
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        PrintStream out = new PrintStream(System.out, true, StandardCharsets.UTF_8);
        String line;
        while ((line = in.readLine()) != null) {
            String[] f = line.split(" ", -1);
            try {
                String result = switch (f[0]) {
                    case "a" -> Long.toString(ArithmeticUtils.addAndCheck(Long.parseLong(f[1]), Long.parseLong(f[2])));
                    case "h" -> hmac(text(hex, f[1]), text(hex, f[2]));
                    case "t" -> hmac(text(hex, f[2]), Long.parseLong(f[1]) + ":" + Long.parseLong(f[3])).substring(0, 16);
                    default -> throw new IllegalStateException("bad op " + f[0]);
                };
                out.println("ok " + hex.formatHex(result.getBytes(StandardCharsets.UTF_8)));
            } catch (ApiMismatch e) {
                out.println("split " + e.getMessage());
            } catch (RuntimeException e) {
                out.println("err " + e.getClass().getName() + " " + (e instanceof ArithmeticException));
            }
        }
    }

    @SuppressWarnings("deprecation")
    private static String hmac(String key, String message) {
        String modern = new HmacUtils(HmacAlgorithms.HMAC_SHA_256, key).hmacHex(message);
        String legacy = HmacUtils.hmacSha256Hex(key, message);
        if (!modern.equals(legacy)) {
            throw new ApiMismatch(legacy + " " + modern);
        }
        return modern;
    }

    private static String text(HexFormat hex, String encoded) {
        return new String(hex.parseHex(encoded), StandardCharsets.UTF_8);
    }

    private static final class ApiMismatch extends RuntimeException {
        ApiMismatch(String message) {
            super(message);
        }
    }
}
