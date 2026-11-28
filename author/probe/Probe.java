import com.harborline.ticketkit.TicketKit;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.HexFormat;

/**
 * Line protocol for check_library.py. Strings travel hex-encoded so whitespace survives.
 * In:  "a x y" | "b hex(word)|-" | "c t hex(word) n"
 * Out: "ok hex(result)" | "err ExceptionClass"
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
                    case "a" -> Long.toString(TicketKit.a(Long.parseLong(f[1]), Long.parseLong(f[2])));
                    case "b" -> TicketKit.b(f[1].equals("-") ? null : text(hex, f[1]));
                    case "c" -> TicketKit.c(Long.parseLong(f[1]), text(hex, f[2]), Long.parseLong(f[3]));
                    default -> throw new IllegalStateException("bad op " + f[0]);
                };
                out.println("ok " + hex.formatHex(result.getBytes(StandardCharsets.UTF_8)));
            } catch (ArithmeticException | IllegalArgumentException e) {
                out.println("err " + e.getClass().getName());
            }
        }
    }

    private static String text(HexFormat hex, String encoded) {
        return new String(hex.parseHex(encoded), StandardCharsets.UTF_8);
    }
}
