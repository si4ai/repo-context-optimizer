#include <assert.h>
#include <calc/ops.h>
#include "util.h"

int main(void) {
    assert(add(2, 3) == 5);
    assert(mul(4, 3) == 12);
    assert(twice(add(1, 1)) == 4);
    return 0;
}
