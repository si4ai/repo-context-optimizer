       IDENTIFICATION DIVISION.
       PROGRAM-ID. TESTTAX.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-AMOUNT           PIC 9(5) VALUE 200.
       01  WS-TAX              PIC 9(5).
       PROCEDURE DIVISION.
       MAIN-PARA.
           CALL "TAXCALC" USING WS-AMOUNT WS-TAX.
           IF WS-TAX NOT = 20
               DISPLAY 'tax failed ' WS-TAX
               MOVE 1 TO RETURN-CODE
           END-IF.
           STOP RUN.
