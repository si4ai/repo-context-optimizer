       IDENTIFICATION DIVISION.
       PROGRAM-ID. TESTSHOW.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY LAYOUT.
       01  WS-AMOUNT           PIC 9(5) VALUE 42.
       01  WS-TEXT             PIC X(9).
       PROCEDURE DIVISION.
       MAIN-PARA.
           CALL "SHOW" USING WS-AMOUNT WS-TEXT.
           IF WS-TEXT NOT = 'TOT=00042'
               DISPLAY 'show failed ' WS-TEXT
               MOVE 1 TO RETURN-CODE
           END-IF.
           STOP RUN.
