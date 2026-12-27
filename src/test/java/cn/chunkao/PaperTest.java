package cn.chunkao;

import org.apache.pdfbox.pdmodel.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.mock.web.*;
import org.springframework.test.web.servlet.MockMvc;
import java.io.ByteArrayOutputStream;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties={"spring.datasource.url=jdbc:h2:mem:papers","planet.admin.password=paperTest_987"})
@AutoConfigureMockMvc
class PaperTest {
    @Autowired MockMvc http;
    MockHttpSession session(String path,String name,String password)throws Exception{
        return (MockHttpSession)http.perform(post("/api/"+path).contentType("application/json")
          .content("{\"name\":\""+name+"\",\"password\":\""+password+"\",\"email\":\"test@local.org\"}"))
          .andExpect(status().isOk()).andReturn().getRequest().getSession();
    }
    @Test void lifecycle()throws Exception{
        http.perform(get("/api/papers")).andExpect(status().isUnauthorized());
        var student=session("register","paperStudent","password123");
        http.perform(get("/api/admin/papers").session(student)).andExpect(status().isForbidden());
        var admin=session("login","planet_admin","paperTest_987");
        var output=new ByteArrayOutputStream();
        try(var pdf=new PDDocument()){pdf.addPage(new PDPage());pdf.save(output);}
        String meta="""
            {"title":"整卷测试","year":2025,"subject":"数学","minutes":60,"choices":2,"points":3,
             "written":"解答题:1:4","answerKey":"AB","reference":"参考讲解"}
            """;
        var file=new MockMultipartFile("file","test.pdf","application/pdf",output.toByteArray());
        http.perform(multipart("/api/admin/papers").file(file).header("X-Planet-Upload","1").param("meta",meta).session(admin))
            .andExpect(status().isOk());
        http.perform(get("/api/papers").session(student)).andExpect(jsonPath("$.length()").value(0));
        http.perform(get("/api/papers/1/file").session(student)).andExpect(status().isNotFound());
        http.perform(post("/api/admin/papers/1/publish").session(admin).contentType("application/json").content("true")).andExpect(status().isOk());
        http.perform(get("/api/papers").session(student)).andExpect(jsonPath("$[0].total").value(10))
            .andExpect(jsonPath("$[0].answerKey").doesNotExist()).andExpect(jsonPath("$[0].reference").doesNotExist());
        http.perform(get("/api/papers/1/file").session(student)).andExpect(content().bytes(output.toByteArray()));
        http.perform(post("/api/papers/1/submit").session(student).contentType("application/json").content("[\"A\"]")).andExpect(status().isBadRequest());
        http.perform(post("/api/papers/1/submit").session(student).contentType("application/json").content("[\"A\",\"C\",\"过程\"]"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.score").value(3)).andExpect(jsonPath("$.answerKey").value("AB"));
        http.perform(get("/api/papers/1/last").session(admin)).andExpect(content().string(""));
        http.perform(get("/api/papers/1/last").session(student)).andExpect(jsonPath("$.answers[2]").value("过程"));
    }
}
