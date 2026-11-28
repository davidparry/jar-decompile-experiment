package com.harborline.ticketkit;

import java.util.Locale;

public final class TicketKit {

    private static final String[] W = {
        "amber", "basalt", "cedar", "cobalt", "delta", "ember", "fjord", "garnet",
        "harbor", "indigo", "juniper", "kestrel", "lumen", "marble", "nectar", "onyx",
        "pewter", "quartz", "raven", "sable", "tundra", "umber", "velvet", "willow"
    };

    private static final long S = 0xF98AAEC9C3D83D2EL;

    private TicketKit() {
    }

    public static long a(long x, long y) {
        return Math.addExact(x, y);
    }

    public static String b(String w) {
        if (w == null) {
            throw new IllegalArgumentException("word is required");
        }
        String k = w.strip().toLowerCase(Locale.ROOT);
        for (String v : W) {
            if (v.equals(k)) {
                return v;
            }
        }
        throw new IllegalArgumentException("unsupported word: " + w);
    }

    public static String c(long t, String w, long n) {
        int i = idx(w);
        long h = S ^ (n * 0x9E3779B97F4A7C15L);
        h = Long.rotateLeft(h, i + 7) ^ ((long) i << 40);
        for (int j = 0; j < w.length(); j++) {
            h = Long.rotateLeft(h ^ ((long) w.charAt(j) * (j + 1) * 0x100000001B3L), 11) + j;
        }
        long q = Math.floorDiv(t, 60_000L);
        h ^= Long.rotateRight(q * 0xC2B2AE3D27D4EB4FL, (int) Math.floorMod(q, 64L));
        h = m(h);
        String p = W[(int) Math.floorMod(h, (long) W.length)];
        String r = W[(int) Math.floorMod(h >>> 17, (long) W.length)];
        return p + "~" + r + ":" + Long.toUnsignedString(h >>> 23, 36);
    }

    private static int idx(String w) {
        if (w != null) {
            for (int i = 0; i < W.length; i++) {
                if (W[i].equals(w)) {
                    return i;
                }
            }
        }
        throw new IllegalArgumentException("unsupported word: " + w);
    }

    private static long m(long z) {
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        return z ^ (z >>> 31);
    }
}
