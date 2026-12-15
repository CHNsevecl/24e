#include "board_analyse.hpp"

void anlnayse(cv::Mat img)
{
    std::vector<std::vector<int>> chess_board={{0,0,0},{0,0,0},{0,0,0}}; 

    //像素步长
    int width_step = chessboard_width / 3;
    int height_step = chessboard_height / 3;

    //
    for (int i=0; i<3; i++){
        for (int j=0;j<3;j++){
            int count_black = 0;
            int count_white = 0;
            for(int y = i*height_step; y < (i+1)*height_step;y++){
                for(int x = j*height_step; x < (j+1)*height_step;x++){
                    const cv::Vec3b& pixel = img.at<cv::Vec3b>(y,x);
                    int b = pixel[0];
                    int g = pixel[1];
                    int r = pixel[2];
                    if (b <= 100 && g <= 100 && r <= 100) {
                        count_black++;
                    } else if (b >= 180 && g >= 180 && r >= 180) {
                        count_white++;
                    }
                    
                }
            }

            if(static_cast<double> (count_black) / ((width_step-4)*(height_step-4) )> 0.35){
                chess_board[i][j] = 1;
                std::cout << static_cast<double> (count_black) / ((width_step-4)*(height_step-4) )<<std::endl;
            }
            if(static_cast<double> (count_white) / ((width_step-4)*(height_step-4)) > 0.35){
                chess_board[i][j] = 2;
                std::cout << static_cast<double> (count_white) / ((width_step-4)*(height_step-4))<<std::endl;
            }

        }
    }

    for (auto datas:chess_board){
        for (auto data:datas){
            std::cout << data;
        }
        std::cout << std::endl;
    }

    return;
}

chess_point find_chess(cv::Mat img,std::vector<cv::Point> board_point){
    
}