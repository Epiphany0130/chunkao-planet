package cn.chunkao;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.test.web.servlet.MockMvc;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties="spring.datasource.url=jdbc:h2:mem:pilot")
@AutoConfigureMockMvc
class StudentTest {
    @Autowired MockMvc http;
    @Test void guest() throws Exception {
        http.perform(get("/api/questions")).andExpect(status().isUnauthorized());
        http.perform(post("/api/submit").contentType("application/json").content("{\"ids\":[1],\"answers\":[0]}"))
            .andExpect(status().isUnauthorized());
    }
    @Test void accountAndPractice() throws Exception {
        String data = """
        {"name":"小星星","email":"star@example.org","password":"planet123"}
        """;
        var session = (MockHttpSession) http.perform(post("/api/register").contentType("application/json").content(data))
            .andExpect(status().isOk()).andReturn().getRequest().getSession();
        http.perform(get("/api/questions").session(session)).andExpect(status().isOk())
            .andExpect(jsonPath("$[0].answer").doesNotExist()).andExpect(jsonPath("$[0].note").doesNotExist());
        http.perform(post("/api/submit").session(session).contentType("application/json").content("{\"ids\":[1],\"answers\":[0]}"))
            .andExpect(status().isOk()).andExpect(jsonPath("$[0].note").isNotEmpty());
        http.perform(post("/api/logout").contentType("application/json").content("{}").session(session)).andExpect(status().isOk());
        for (String id : new String[]{"小星星","STAR@example.org"}) {
            http.perform(post("/api/login").contentType("application/json").content(data.replace("小星星",id)))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1));
        }
        http.perform(post("/api/login").contentType("application/json").content(data.replace("planet123","incorrect")))
            .andExpect(status().isUnauthorized());
    }
}
