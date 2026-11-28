package com.harborline.tickets;

import com.fasterxml.jackson.databind.JsonNode;
import org.apache.commons.codec.digest.HmacAlgorithms;
import org.apache.commons.codec.digest.HmacUtils;
import org.apache.commons.math3.exception.MathArithmeticException;
import org.apache.commons.math3.util.ArithmeticUtils;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import java.util.Locale;
import java.util.Map;
import java.util.Set;

@RestController
public class TicketController {

    private static final Set<String> WORDS = Set.of(
            "amber", "basalt", "cedar", "cobalt", "delta", "ember", "fjord", "garnet",
            "harbor", "indigo", "juniper", "kestrel", "lumen", "marble", "nectar", "onyx",
            "pewter", "quartz", "raven", "sable", "tundra", "umber", "velvet", "willow");
    private static final int TICKET_LENGTH = 16;

    @PostMapping("/api/tickets")
    public ResponseEntity<Map<String, Object>> create(@RequestBody JsonNode body) {
        if (body == null || !body.isObject()) {
            return error(HttpStatus.BAD_REQUEST, "request body must be a JSON object");
        }
        long left;
        long right;
        long epochMillis;
        String word;
        try {
            left = longField(body, "left");
            right = longField(body, "right");
            epochMillis = longField(body, "epochMillis");
            word = stringField(body, "word");
        } catch (IllegalArgumentException e) {
            return error(HttpStatus.BAD_REQUEST, e.getMessage());
        }

        String canonical = word.strip().toLowerCase(Locale.ROOT);
        if (!WORDS.contains(canonical)) {
            return error(HttpStatus.BAD_REQUEST, "unsupported word");
        }
        long sum;
        try {
            sum = ArithmeticUtils.addAndCheck(left, right);
        } catch (MathArithmeticException e) {
            return error(HttpStatus.UNPROCESSABLE_ENTITY, "left + right overflows a signed 64-bit integer");
        }
        String ticket = new HmacUtils(HmacAlgorithms.HMAC_SHA_256, canonical)
                .hmacHex(epochMillis + ":" + sum)
                .substring(0, TICKET_LENGTH);
        return ResponseEntity.ok(Map.of("sum", sum, "ticket", ticket));
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    public ResponseEntity<Map<String, Object>> unreadable(HttpMessageNotReadableException e) {
        return error(HttpStatus.BAD_REQUEST, "request body is not valid JSON");
    }

    private static long longField(JsonNode body, String name) {
        JsonNode node = body.get(name);
        if (node == null || node.isNull()) {
            throw new IllegalArgumentException(name + " is required");
        }
        if (!node.isIntegralNumber() || !node.canConvertToLong()) {
            throw new IllegalArgumentException(name + " must be a signed 64-bit integer");
        }
        return node.longValue();
    }

    private static String stringField(JsonNode body, String name) {
        JsonNode node = body.get(name);
        if (node == null || node.isNull()) {
            throw new IllegalArgumentException(name + " is required");
        }
        if (!node.isTextual()) {
            throw new IllegalArgumentException(name + " must be a string");
        }
        return node.textValue();
    }

    private static ResponseEntity<Map<String, Object>> error(HttpStatus status, String message) {
        return ResponseEntity.status(status).body(Map.of("error", message));
    }
}
