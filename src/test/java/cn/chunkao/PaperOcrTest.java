package cn.chunkao;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.MockMvc;

import java.io.ByteArrayOutputStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {"spring.datasource.url=jdbc:h2:mem:paperocr", "planet.admin.password=ocrAdminPass_123"})
@AutoConfigureMockMvc
class PaperOcrTest {
    @Autowired MockMvc http;
    @Autowired PaperOcrService ocrService;
    @Autowired ObjectMapper json;

    MockHttpSession session(String path, String name, String password) throws Exception {
        return (MockHttpSession) http.perform(post("/api/" + path).contentType("application/json")
                .content("{\"name\":\"" + name + "\",\"password\":\"" + password + "\",\"email\":\"" + name + "@local.org\"}"))
            .andExpect(status().isOk()).andReturn().getRequest().getSession();
    }

    @Test
    void structuredQuestionsSecurityAndReviewProtection() throws Exception {
        // 1. 游客被拦截
        http.perform(get("/api/papers/1/questions")).andExpect(status().isUnauthorized());
        http.perform(get("/api/papers/1/crop?page=1")).andExpect(status().isUnauthorized());
        http.perform(get("/api/papers/1/solutions")).andExpect(status().isUnauthorized());

        var student = session("register", "ocrStudent", "password123");
        var admin = session("login", "planet_admin", "ocrAdminPass_123");

        // 2. 普通学生无法访问管理接口
        http.perform(get("/api/admin/papers/ocr-summary").session(student)).andExpect(status().isForbidden());
        http.perform(get("/api/admin/papers/1/questions").session(student)).andExpect(status().isForbidden());
        http.perform(post("/api/admin/papers/1/ocr").session(student).contentType("application/json").content("{}"))
            .andExpect(status().isForbidden());

        // 3. 管理员上传一套试卷（先草稿状态）
        var output = new ByteArrayOutputStream();
        try (var pdf = new PDDocument()) {
            pdf.addPage(new PDPage());
            pdf.save(output);
        }
        String meta = """
            {"title":"OCR结构化测试卷","year":2024,"subject":"C 语言","minutes":90,"choices":2,"points":3,
             "written":"简答题:1:4","answerKey":"AB","reference":"主观题参考答案"}
            """;
        var file = new MockMultipartFile("file", "ocr-test.pdf", "application/pdf", output.toByteArray());
        http.perform(multipart("/api/admin/papers").file(file).header("X-Planet-Upload", "1").param("meta", meta).session(admin))
            .andExpect(status().isOk());

        // 4. 模拟 OCR 解析入库 3 道题
        String parsedJson = """
            [
              {"sectionName":"单项选择题","sectionIndex":0,"originalNumber":"1","sortOrder":0,"questionType":"SINGLE_CHOICE",
               "stem":"下列合法的C语言标识符是","options":["2name","float","_name","my-name"],"answer":"C","analysis":"下划线开头合法",
               "points":3,"sourcePage":1,"sourceRegions":[{"page":1,"bbox":[0.1,0.1,0.9,0.3]}],"hasImage":false,"hasCode":false,
               "ocrConfidence":0.99,"reviewStatus":"AUTO_OK"},
              {"sectionName":"单项选择题","sectionIndex":0,"originalNumber":"2","sortOrder":1,"questionType":"SINGLE_CHOICE",
               "stem":"printf属于哪个头文件","options":["math.h","stdio.h","string.h","stdlib.h"],"answer":"B","analysis":"标准输入输出",
               "points":3,"sourcePage":1,"sourceRegions":[{"page":1,"bbox":[0.1,0.3,0.9,0.5]}],"hasImage":false,"hasCode":true,
               "ocrConfidence":0.82,"reviewStatus":"NEEDS_REVIEW"},
              {"sectionName":"简答题","sectionIndex":1,"originalNumber":"1","sortOrder":2,"questionType":"SHORT_ANSWER",
               "stem":"简述指针的作用","options":[],"answer":"","analysis":"间接访问内存",
               "points":4,"sourcePage":1,"sourceRegions":[{"page":1,"bbox":[0.1,0.5,0.9,0.8]}],"hasImage":false,"hasCode":false,
               "ocrConfidence":0.95,"reviewStatus":"AUTO_OK"}
            ]
            """;
        int[] stats = ocrService.saveParsedQuestions(1L, json.readTree(parsedJson));
        assertThat(stats).containsExactly(3, 1);

        // 草稿状态学生无法读取题目与截图
        http.perform(get("/api/papers/1/questions").session(student)).andExpect(status().isNotFound());
        http.perform(get("/api/papers/1/crop?page=1&x1=0.1&y1=0.1&x2=0.9&y2=0.3").session(student)).andExpect(status().isNotFound());

        // 5. 发布试卷后，学生端可读结构化题目，但绝不泄露答案和解析
        http.perform(post("/api/admin/papers/1/publish").session(admin).contentType("application/json").content("true"))
            .andExpect(status().isOk());

        http.perform(get("/api/papers/1/questions").session(student))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.length()").value(3))
            .andExpect(jsonPath("$[0].stem").value("下列合法的C语言标识符是"))
            .andExpect(jsonPath("$[0].options.length()").value(4))
            .andExpect(jsonPath("$[0].answer").doesNotExist())
            .andExpect(jsonPath("$[0].analysis").doesNotExist());

        // 交卷前学生无法拉取 solutions
        http.perform(get("/api/papers/1/solutions").session(student)).andExpect(status().isForbidden());

        // 原题区域高清截图返回有效 PNG
        byte[] png = http.perform(get("/api/papers/1/crop?page=1&x1=0.1&y1=0.1&x2=0.9&y2=0.3").session(student))
            .andExpect(status().isOk())
            .andExpect(content().contentType("image/png"))
            .andReturn().getResponse().getContentAsByteArray();
        assertThat(png.length).isGreaterThan(100);
        assertThat(png[0]).isEqualTo((byte) 0x89);
        assertThat(png[1]).isEqualTo((byte) 'P');

        // 6. 管理员人工校对第 2 题并标记为 REVIEWED
        var adminQs = json.readTree(http.perform(get("/api/admin/papers/1/questions").session(admin))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsString());
        long q2Id = adminQs.get(1).get("id").asLong();

        String editBody = """
            {"sectionName":"单项选择题","originalNumber":"2","questionType":"SINGLE_CHOICE",
             "stem":"printf() 函数声明在哪个头文件中？","options":["math.h","stdio.h","string.h","stdlib.h"],
             "answer":"B","analysis":"人工校对后的精确解析","answerSource":"KB","points":3,"reviewStatus":"REVIEWED"}
            """;
        http.perform(post("/api/admin/papers/1/questions/" + q2Id).session(admin).contentType("application/json").content(editBody))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.reviewStatus").value("REVIEWED"))
            .andExpect(jsonPath("$.answerSource").value("KB"))
            .andExpect(jsonPath("$.stem").value("printf() 函数声明在哪个头文件中？"));

        // 7. 模拟再次自动识别：已人工校对的 q2 绝不能被覆盖！
        ocrService.saveParsedQuestions(1L, json.readTree(parsedJson));
        http.perform(get("/api/admin/papers/1/questions").session(admin))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$[1].stem").value("printf() 函数声明在哪个头文件中？"))
            .andExpect(jsonPath("$[1].reviewStatus").value("REVIEWED"));

        // 8. 恢复原始 OCR 快照应生效
        http.perform(post("/api/admin/papers/1/questions/" + q2Id + "/restore").session(admin).contentType("application/json").content("{}"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.stem").value("printf属于哪个头文件"))
            .andExpect(jsonPath("$.reviewStatus").value("NEEDS_REVIEW"));

        // 9. 学生交卷后，允许拉取 solutions 并进行主观题自评（对/半对/错）
        var submitJson = json.readTree(http.perform(post("/api/papers/1/submit").session(student)
                .contentType("application/json").content("[\"A\",\"B\",\"指针用于间接访问\"]"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.score").value(6))
            .andReturn().getResponse().getContentAsString());
        long runId = submitJson.get("runId").asLong();

        // 主观题满分 4 分：半对得 2.0 分，答对得 4.0 分，答错得 0.0 分
        http.perform(post("/api/papers/1/runs/" + runId + "/self-grade").session(student)
                .contentType("application/json").content("{\"sortOrder\":2,\"grade\":\"HALF\"}"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.writtenScore").value(2.0))
            .andExpect(jsonPath("$.selfGrades['2']").value("HALF"));

        // 其他学生无法修改别人的答卷自评
        var other = session("register", "otherStudent", "password123");
        http.perform(post("/api/papers/1/runs/" + runId + "/self-grade").session(other)
                .contentType("application/json").content("{\"sortOrder\":2,\"grade\":\"FULL\"}"))
            .andExpect(status().isNotFound());

        http.perform(get("/api/papers/1/solutions").session(student))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$[0].answer").value("C"))
            .andExpect(jsonPath("$[1].analysis").value("标准输入输出"));
    }
}
