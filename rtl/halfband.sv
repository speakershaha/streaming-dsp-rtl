// 48 -> 24 ksps logical stream. All ports synchronous to clk.
// One registered output. A cut applies before evaluating the first new sample.
module halfband (
    input wire clk, input wire rst,
    input wire cut, input wire emit,
    input wire s_valid, output wire s_ready, input wire signed [15:0] s_data,
    output wire m_valid, input wire m_ready, output reg signed [15:0] m_data
);
    reg signed [15:0] history [1:26];
    reg full;
    assign m_valid = !rst && full;
    assign s_ready = !rst && (!full || m_ready);
    wire take = s_ready && s_valid;
    wire signed [15:0] x [0:26];
    assign x[0] = s_data;
    genvar j;
    generate for (j=1; j<=26; j=j+1) begin: taps
        assign x[j] = cut ? 16'sd0 : history[j];
    end endgenerate

    function signed [15:0] coef;
        input integer p;
        begin
            case (p)
                0: coef = 13;
                1: coef = -73;
                2: coef = 233;
                3: coef = -587;
                4: coef = 1314;
                5: coef = -2953;
                6: coef = 10245;
                default: coef = 0;
            endcase
        end
    endfunction

    // 32768 * sum(abs(h_int)) = 1547304960. All partial sums fit int32.
    wire signed [31:0] term [0:7];
    generate for (j=0; j<7; j=j+1) begin: pair
        localparam signed [15:0] C = coef(j);
        wire signed [16:0] pre = x[2*j] + x[26-2*j];
        assign term[j] = pre * C;
    end endgenerate
    assign term[7] = x[13] * 16'sd16384;
    wire signed [31:0] lo = (term[0]+term[1]) + (term[2]+term[3]);
    wire signed [31:0] hi = (term[4]+term[5]) + (term[6]+term[7]);
    wire signed [31:0] acc = lo + hi;
    // Nearest, exact halves away from zero. Arithmetic shift rounds down.
    wire signed [31:0] biased = acc + (acc[31] ? 32'sd16383 : 32'sd16384);
    wire signed [31:0] q = biased >>> 15;
    wire signed [15:0] clipped = (q > 32'sd32767) ? 16'sh7fff :
                                  (q < -32'sd32768) ? 16'sh8000 : q[15:0];
    integer i;
    always @(posedge clk) begin
        if (rst) begin
            full <= 0;
            m_data <= 0;
            for (i=1; i<=26; i=i+1) history[i] <= 0;
        end else begin
            if (full && m_ready) full <= 0;
            if (take) begin
                for (i=26; i>1; i=i-1) history[i] <= cut ? 16'sd0 : history[i-1];
                history[1] <= s_data;
                if (emit) begin
                    full <= 1;
                    m_data <= clipped;
                end
            end
        end
    end
endmodule
