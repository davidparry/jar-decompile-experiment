package com.harborline.tickets;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@WebMvcTest(TicketController.class)
class TicketControllerTest {

    @Autowired
    MockMvc mvc;

    @Test
    void matchesTheOldSystem() throws Exception {
        mvc.perform(post("/api/tickets").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"left\":17,\"right\":25,\"word\":\" Cobalt \",\"epochMillis\":1795752000123}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.sum").value(42))
                .andExpect(jsonPath("$.ticket").value("juniper~delta:p3lxpxf7"));
    }

    @Test
    void rejectsOverflow() throws Exception {
        mvc.perform(post("/api/tickets").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"left\":9223372036854775807,\"right\":1,\"word\":\"cobalt\",\"epochMillis\":0}"))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.error").isString());
    }

    @Test
    void rejectsDecimalsAndStrings() throws Exception {
        for (String left : new String[] {"1.5", "\"17\""}) {
            mvc.perform(post("/api/tickets").contentType(MediaType.APPLICATION_JSON)
                            .content("{\"left\":" + left + ",\"right\":25,\"word\":\"cobalt\",\"epochMillis\":0}"))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.error").isString());
        }
    }

    @Test
    void rejectsUnsupportedWord() throws Exception {
        mvc.perform(post("/api/tickets").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"left\":1,\"right\":2,\"word\":\"nope\",\"epochMillis\":0}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").isString());
    }
}
