import org.springframework.web.bind.annotation.GetMapping
import org.springframework.web.bind.annotation.PostMapping
import org.springframework.web.bind.annotation.RequestMapping
import org.springframework.web.bind.annotation.RestController

@RestController
@RequestMapping("/users")
class Users {
    @GetMapping
    fun list() = listOf<String>()

    @GetMapping("/{id}")
    fun get() = ""

    @PostMapping
    fun create() {}
}
