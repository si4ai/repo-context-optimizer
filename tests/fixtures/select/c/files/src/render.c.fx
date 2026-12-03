#include <stdio.h>
#include <calc/render.h>
#include "brackets.h"

void render(char *buf, int x) { sprintf(buf, OPEN "%d" CLOSE, x); }
