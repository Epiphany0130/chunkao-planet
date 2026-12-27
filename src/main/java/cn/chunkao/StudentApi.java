package cn.chunkao;

import jakarta.servlet.http.HttpServletRequest;
import org.springframework.core.io.ClassPathResource;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.util.*;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.springframework.http.HttpStatus.*;

@RestController
@RequestMapping("/api")
public class StudentApi {
    record Login(String name, String email, String password) {}
    record Student(long id, String name, String hash) {}
    record Profile(String name, int total, int correct, List<Integer> wrong, boolean admin) {}
    record Question(int id, String subject, String topic, String text, List<String> options) {}
    record Key(int answer, String note, String video) {}
    record Paper(List<Integer> ids, List<Integer> answers) {}

    private final JdbcTemplate db;
    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder(11);
    private final List<Question> questions = new ArrayList<>();
    private final Map<Integer,Key> keys = new HashMap<>();

    StudentApi(JdbcTemplate db) throws IOException {
        this.db = db;
        var source = new ClassPathResource("bank.txt").getContentAsString(UTF_8);
        for (String line : source.lines().toList()) {
            String[] p = line.split("\\|");
            int id = Integer.parseInt(p[0]);
            questions.add(new Question(id, p[1], p[2], p[3].replace("\\n","\n"), List.of(p[4],p[5],p[6],p[7])));
            var key = new Key(Integer.parseInt(p[8]), p[9], p.length > 10 ? p[10] : null);
            if (keys.put(id,key) != null || key.answer < 0 || key.answer > 3) throw new IOException("Invalid question " + id);
        }
    }

    static long user(HttpServletRequest req) {
        var session = req.getSession(false);
        if (session == null || !(session.getAttribute("id") instanceof Long id))
            throw new ResponseStatusException(UNAUTHORIZED);
        return id;
    }

    @PostMapping(value="/register", consumes="application/json")
    @Transactional
    public Profile register(@RequestBody Login login, HttpServletRequest req) {
        if (login.name == null || !login.name.strip().matches("[\\p{IsHan}A-Za-z0-9_-]{2,24}")
            || login.email == null || login.email.length()>254 || !login.email.strip().matches("[^@\\s]+@[^@\\s]+\\.[^@\\s]+")
            || login.password == null || login.password.length()<8 || login.password.getBytes(UTF_8).length>72)
            throw new ResponseStatusException(BAD_REQUEST);
        if (login.name.strip().equalsIgnoreCase("planet_admin")) throw new ResponseStatusException(CONFLICT);
        try {
            db.update("insert into students(name,email,secret) values (?,?,?)",
                login.name.strip(), login.email.strip().toLowerCase(Locale.ROOT), encoder.encode(login.password));
        } catch (DuplicateKeyException e) {
            throw new ResponseStatusException(CONFLICT);
        }
        return login(login,req);
    }

    @PostMapping(value="/login", consumes="application/json")
    public Profile login(@RequestBody Login login, HttpServletRequest req) {
        if (login.name == null || login.password == null || login.password.getBytes(UTF_8).length>72)
            throw new ResponseStatusException(UNAUTHORIZED);
        String name = login.name.strip();
        var matches = db.query("select id,name,secret from students where name=? or email=?",
            (rs,i) -> new Student(rs.getLong(1),rs.getString(2),rs.getString(3)),name,name.toLowerCase(Locale.ROOT));
        if (matches.isEmpty() || !encoder.matches(login.password,matches.getFirst().hash))
            throw new ResponseStatusException(UNAUTHORIZED);
        var student = matches.getFirst();
        var session = req.getSession();
        req.changeSessionId();
        session.setAttribute("id", student.id);
        session.setAttribute("name", student.name);
        return me(req);
    }

    @PostMapping(value="/logout", consumes="application/json")
    public void logout(HttpServletRequest req) {
        if (req.getSession(false)!=null) req.getSession().invalidate();
    }

    @GetMapping("/me")
    public Profile me(HttpServletRequest req) {
        if (req.getSession(false)==null) return null;
        long id = user(req);
        String name = (String)req.getSession().getAttribute("name");
        var wrong = db.queryForList("""
            select question from attempts where not correct and id in
            (select max(id) from attempts where student=? group by question) order by id desc
            """,Integer.class,id);
        boolean admin = Boolean.TRUE.equals(db.queryForObject("select is_admin from students where id=?",Boolean.class,id));
        return db.queryForObject("select count(*),count(case when correct then 1 end) from attempts where student=?",
            (rs,i) -> new Profile(name,rs.getInt(1),rs.getInt(2),wrong,admin),id);
    }

    @GetMapping("/questions")
    public List<Question> questions(HttpServletRequest req) {
        user(req);
        return questions;
    }

    @PostMapping(value="/submit", consumes="application/json")
    @Transactional
    public List<Key> submit(@RequestBody Paper paper, HttpServletRequest req) {
        long id = user(req);
        if (paper.ids == null || paper.answers == null || paper.ids.isEmpty() ||
            paper.ids.size()!=paper.answers.size() || new HashSet<>(paper.ids).size()!=paper.ids.size())
            throw new ResponseStatusException(BAD_REQUEST);
        List<Key> result = new ArrayList<>();
        for (int i=0; i<paper.ids.size(); i++) {
            var q = paper.ids.get(i);
            var key = keys.get(q);
            var choice = paper.answers.get(i);
            if (key==null || choice==null || choice<0 || choice>3)
                throw new ResponseStatusException(BAD_REQUEST);
            db.update("insert into attempts(student, question, correct) values (?,?,?)",id,q,choice==key.answer);
            result.add(key);
        }
        return result;
    }
}
