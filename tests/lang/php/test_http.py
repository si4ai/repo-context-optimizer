"""PHP route extractor: Laravel route facade and Symfony Route attributes."""
from rco.core.model import SourceFile
from rco.lang.php.http import PhpHttpExtractor


def read(text, path="x.php"):
    return PhpHttpExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


LARAVEL = '''<?php
Route::get('/health', fn() => 'ok');
Route::prefix('api')->middleware('auth')->group(function () {
    Route::get('users', [UserController::class, 'index']);
    Route::match(['get', 'post'], '/m', 'x');
    Route::apiResource('photos', PhotoController::class);
});
Route::group(['prefix' => 'admin'], function () { Route::delete('/x', 'y'); });
Route::resource('posts', P::class);
$cache->get('key');
'''

SYMFONY = '''<?php
#[Route('/api/users')]
class UserController {
    #[Route('/', name: 'list', methods: ['GET'])]
    public function list() {}
    #[Route('/{id}', methods: ['GET', 'PUT'])]
    public function one() {}
    /**
     * @Route("/legacy", methods={"POST"})
     */
    public function legacy() {}
    #[Route('/any')]
    public function any() {}
}
'''


def test_laravel_routes_take_group_prefixes_and_expand_resources():
    got = names(read(LARAVEL))
    assert got[:2] == ["GET /health", "GET /api/users"]
    assert "GET /api/m" in got and "POST /api/m" in got
    assert [n for n in got if "photos" in n] == [
        "GET /api/photos", "POST /api/photos", "GET /api/photos/{photo}", "PUT /api/photos/{photo}",
        "DELETE /api/photos/{photo}"]
    assert "DELETE /admin/x" in got and "GET /posts/{post}/edit" in got
    assert not any("key" in n for n in got)


def test_symfony_routes_join_the_class_prefix_and_default_to_any():
    assert names(read(SYMFONY)) == ["GET /api/users", "GET /api/users/{id}", "PUT /api/users/{id}",
                                    "POST /api/users/legacy", "ANY /api/users/any"]


def test_a_file_with_no_route_gives_nothing():
    assert read("<?php function get() {}") == []
