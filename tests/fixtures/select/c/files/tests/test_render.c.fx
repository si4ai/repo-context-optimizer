#include <assert.h>
#include <string.h>
#include "calc/render.h"

int main(void) {
    char buf[32];
    render(buf, 5);
    assert(strcmp(buf, "<5>") == 0);
    return 0;
}
