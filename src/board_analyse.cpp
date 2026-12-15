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
    chess_point result;
    // 旋转后，逻辑左下角不一定是画面中最低的点。
    const cv::Rect bounds = cv::boundingRect(board_point);
    cv::Rect upper_roi(0, 0, img.cols, bounds.y);
    cv::Rect lower_roi(0, bounds.br().y, img.cols, img.rows - bounds.br().y);

    chess_process(img, lower_roi, result, "black");
    chess_process(img, upper_roi, result, "white");

    return result;
}

void chess_process(const cv::Mat& img, cv::Rect& roi, chess_point& result, std::string color){
    cv::Mat mask,hsv;
    std::vector<std::vector<cv::Point>> contours;
    cv::cvtColor(img(roi), hsv, cv::COLOR_BGR2HSV);

    if(color == "black"){
        cv::inRange(hsv, cv::Scalar(0, 0, 0),cv::Scalar(179, 255, 150), mask);
    }
    else if(color == "white"){
        cv::inRange(hsv, cv::Scalar(0, 0, 160),cv::Scalar(179, 65, 255), mask);
    }
    else{
        std::cerr << "Unknow color" << std::endl;
    }
    
    cv::findContours(mask, contours, cv::RETR_EXTERNAL,
             cv::CHAIN_APPROX_SIMPLE, roi.tl());


    for (const auto& contour : contours) {
        const double area = cv::contourArea(contour);
        const double perimeter = cv::arcLength(contour, true);
        if (area < 150.0 || perimeter <= 0.0) {
            continue;
        }

        const double circularity = 4.0 * CV_PI * area / (perimeter * perimeter);
        if (circularity < 0.75) {
            continue;
        }

        // 用轮廓质心作为棋子中心
        const cv::Moments m = cv::moments(contour);
        const cv::Point2f center(m.m10 / m.m00, m.m01 / m.m00);
        std::cout << "圆心 " << center << "，圆度 " << circularity << '\n';
        if(color == "black"){
            result.black.push_back(center);
            std::cout << "black" << std::endl;
        }
        else{
            result.white.push_back(center);
            std::cout << "white" << std::endl;
        }
        
    }
}
