import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/users")
class Users {
    @GetMapping
    Object list() { return null; }

    @GetMapping("/{id}")
    Object get() { return null; }

    @PostMapping
    void create() {}
}
