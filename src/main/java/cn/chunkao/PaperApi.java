package cn.chunkao;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.HttpServletRequest;
import org.apache.pdfbox.Loader;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.core.env.Environment;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;
import java.io.IOException;
import java.security.MessageDigest;
import java.util.*;
import static org.springframework.http.HttpStatus.*;
import static cn.chunkao.StudentApi.user;

@RestController
@RequestMapping("/api")
public class PaperApi {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    PaperApi(JdbcTemplate db,ObjectMapper json){this.db=db; this.json=json;}

    @Bean
    ApplicationRunner bootstrapAdmin(Environment env){
        return args -> {
            String password=env.getProperty("planet.admin.password","");
            if(password.isBlank() || db.queryForObject("select count(*) from students where is_admin",Integer.class)>0) return;
            if(password.length()<12) throw new IllegalArgumentException("Admin password must contain 12+ characters");
            db.update("insert into students(name,email,secret,is_admin) values(?,?,?,true)",
                "planet_admin","admin-"+UUID.randomUUID()+"@example.invalid",new BCryptPasswordEncoder(11).encode(password));
        };
    }
    record Meta(String title,int year,String subject,int minutes,int choices,int points,
                String written,String answerKey,String reference){}
    record Group(String label,int count,int points){}
    record Info(long id,String title,int year,String subject,int minutes,int choices,int points,
                String written,List<Group> groups,int total,int count,int pages,boolean published,
                boolean graded,String answerKey,String reference,int runs){}
    record Result(List<String> answers,Integer score,String answerKey,String reference){}

    private long admin(HttpServletRequest req){
        long id=user(req);
        if(!Boolean.TRUE.equals(db.queryForObject("select is_admin from students where id=?",Boolean.class,id)))
            throw new ResponseStatusException(FORBIDDEN);
        return id;
    }
    private static void check(boolean valid){
        if(!valid) throw new ResponseStatusException(BAD_REQUEST);
    }
    private static List<Group> groups(String written){
        var parts=new ArrayList<Group>();
        for(String line:written.lines().toList()){
            if(line.isBlank()) continue;
            var f=line.strip().split("[:：]",-1);
            check(f.length==3 && !f[0].isBlank() && f[1].matches("[1-9][0-9]{0,2}") && f[2].matches("[1-9][0-9]{0,2}"));
            parts.add(new Group(f[0],Integer.parseInt(f[1]),Integer.parseInt(f[2])));
        }
        return parts;
    }
    private static int size(List<Group> groups){return groups.stream().mapToInt(Group::count).sum();}
    private static void validate(Meta m){
        check(m!=null && m.title!=null && !m.title.isBlank() && m.title.length()<=120
            && (m.year==0 || m.year>=1990 && m.year<=2100) && m.subject!=null && !m.subject.isBlank() && m.subject.length()<=40
            && m.minutes>=1 && m.minutes<=600 && m.choices>=0 && m.choices<=300
            && m.points>0 && m.points<=100 && m.written!=null && m.written.length()<=2000
            && m.reference!=null && m.reference.length()<=100000 && m.answerKey!=null
            && (m.answerKey.isEmpty() || m.answerKey.matches("[ABCD]+") && m.answerKey.length()==m.choices));
        int count=m.choices+size(groups(m.written));
        check(count>0 && count<=300);
    }
    private static final String LIST="""
        select p.id,title,exam_year,subject,minutes,choices,points,written,pages,published,
        answer_key,reference_text,(select count(*) from paper_runs r where r.paper=p.id and (student=? or ?)) as runs
        from papers p
        """;
    private RowMapper<Info> mapper(boolean editor){
        return (rs,i)->{
            int choices=rs.getInt("choices"),points=rs.getInt("points");
            String key=rs.getString("answer_key"),written=rs.getString("written");
            var parts=groups(written);
            int total=choices*points+parts.stream().mapToInt(g->g.count*g.points).sum();
            return new Info(rs.getLong("id"),rs.getString("title"),rs.getInt("exam_year"),rs.getString("subject"),
                rs.getInt("minutes"),choices,points,written,parts,total,choices+size(parts),rs.getInt("pages"),
                rs.getBoolean("published"),!key.isEmpty(),editor?key:null,editor?rs.getString("reference_text"):null,rs.getInt("runs"));
        };
    }
    @GetMapping("/admin/papers")
    public List<Info> manage(HttpServletRequest r){
        return db.query(LIST+" order by id desc",mapper(true),admin(r),true);
    }
    @GetMapping("/papers")
    public List<Info> available(HttpServletRequest r){
        return db.query(LIST+" where published order by exam_year desc,id",mapper(false),user(r),false);
    }
    @ExceptionHandler(DuplicateKeyException.class)
    @ResponseStatus(CONFLICT)
    public void duplicate(){}

    @PostMapping(value="/admin/papers",consumes="multipart/form-data")
    public void upload(HttpServletRequest req,@RequestParam MultipartFile file,@RequestParam String meta,
                       @RequestHeader("X-Planet-Upload") String header)throws Exception{
        admin(req);
        check(header.equals("1"));
        Meta m;
        try{m=json.readValue(meta,Meta.class);}catch(IOException e){throw new ResponseStatusException(BAD_REQUEST);}
        validate(m);
        var bytes=file.getBytes();
        check(bytes.length>5 && bytes[0]=='%' && bytes[1]=='P' && bytes[2]=='D' && bytes[3]=='F');
        int pages;
        try(var pdf=Loader.loadPDF(bytes)){
            pages=pdf.getNumberOfPages();
            check(!pdf.isEncrypted() && pages>0 && pages<=200);
        }catch(IOException e){throw new ResponseStatusException(BAD_REQUEST);}
        String hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        db.update("""
            insert into papers(title,exam_year,subject,minutes,choices,points,written,answer_key,reference_text,pages,source_pdf,fingerprint)
            values(?,?,?,?,?,?,?,?,?,?,?,?)
            """,m.title.strip(),m.year,m.subject.strip(),m.minutes,m.choices,m.points,m.written,m.answerKey,m.reference,pages,bytes,hash);
    }
    @PostMapping(value="/admin/papers/{id}/edit",consumes="application/json")
    @Transactional
    public void edit(HttpServletRequest req,@PathVariable long id,@RequestBody Meta m){
        admin(req);validate(m);
        var old=lock(id);
        if(old.published || old.runs>0 && (old.choices!=m.choices || old.points!=m.points
                || !old.written.equals(m.written) || !old.answerKey.equals(m.answerKey)))
            throw new ResponseStatusException(CONFLICT);
        db.update("""
            update papers set title=?,exam_year=?,subject=?,minutes=?,choices=?,points=?,written=?,answer_key=?,reference_text=? where id=?
            """,m.title.strip(),m.year,m.subject.strip(),m.minutes,m.choices,m.points,m.written,m.answerKey,m.reference,id);
    }
    @PostMapping(value="/admin/papers/{id}/publish",consumes="application/json")
    public void publish(HttpServletRequest req,@PathVariable long id,@RequestBody boolean state){
        admin(req);
        if(db.update("update papers set published=? where id=?",state,id)==0)throw new ResponseStatusException(NOT_FOUND);
    }
    @PostMapping(value="/admin/papers/{id}/remove",consumes="application/json")
    @Transactional
    public void remove(HttpServletRequest req,@PathVariable long id){
        admin(req);
        var p=lock(id);
        if(p.published || p.runs>0)throw new ResponseStatusException(CONFLICT);
        db.update("delete from papers where id=?",id);
    }
    @GetMapping("/papers/{id}/file")
    public ResponseEntity<byte[]> file(HttpServletRequest req,@PathVariable long id){
        long uid=user(req);
        var files=db.query("select source_pdf from papers where id=? and (published or exists(select 1 from students where id=? and is_admin))",
            (rs,i)->rs.getBytes(1),id,uid);
        if(files.isEmpty())throw new ResponseStatusException(NOT_FOUND);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).contentType(MediaType.APPLICATION_PDF)
            .header("Content-Disposition","attachment; filename=paper-"+id+".pdf").body(files.getFirst());
    }
    private Info lock(long id){
        if(db.queryForList("select id from papers where id=? for update",Long.class,id).isEmpty())
            throw new ResponseStatusException(NOT_FOUND);
        return db.queryForObject(LIST+" where id=?",mapper(true),0,true,id);
    }
    @PostMapping(value="/papers/{id}/submit",consumes="application/json")
    @Transactional
    public Result submit(HttpServletRequest req,@PathVariable long id,@RequestBody List<String> answers)throws Exception{
        long student=user(req);
        var p=lock(id);
        if(!p.published)throw new ResponseStatusException(NOT_FOUND);
        check(answers.size()==p.count && answers.stream().allMatch(a->a!=null && a.length()<=5000)
            && answers.stream().anyMatch(a->!a.isBlank()));
        int score=0;
        for(int i=0;i<p.choices;i++){
            check(answers.get(i).matches("[ABCD]?"));
            if(p.graded && answers.get(i).equals(p.answerKey.substring(i,i+1))) score+=p.points;
        }
        Integer awarded=p.graded?score:null;
        db.update("insert into paper_runs(student,paper,responses,score) values(?,?,?,?)",student,id,json.writeValueAsString(answers),awarded);
        return new Result(answers,awarded,p.answerKey,p.reference);
    }
    @GetMapping("/papers/{id}/last")
    public Result last(HttpServletRequest req,@PathVariable long id)throws IOException{
        var rows=db.query("""
            select responses,score,answer_key,reference_text from paper_runs r join papers p on p.id=r.paper
            where student=? and paper=? and published order by r.id desc limit 1
            """,(rs,i)->new Object[]{rs.getString(1),rs.getObject(2),rs.getString(3),rs.getString(4)},user(req),id);
        if(rows.isEmpty())return null;
        var row=rows.getFirst();
        return new Result(Arrays.asList(json.readValue((String)row[0],String[].class)),(Integer)row[1],(String)row[2],(String)row[3]);
    }
}
